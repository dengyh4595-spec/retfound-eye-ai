"""CFP-9 RETFound inference service.

Loads the frozen Stage 2 seed-42 checkpoint and exposes the HTTP contract used by
the Tongzhi backend.  This service performs inference only; it never trains or
selects thresholds/calibration.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from PIL import Image
from torchvision import transforms

HERE = Path(__file__).resolve().parent
CHECKPOINT = Path(os.environ.get("CFP9_CHECKPOINT", HERE / "checkpoints" / "stage2_seed42_best.pt"))
MODEL_KEY = os.environ.get("CFP9_MODEL_KEY", "stage2_seed42")
RETFOUND_DIR = Path(os.environ.get("CFP9_RETFOUND_DIR", HERE / "third_party" / "RETFound-main"))
LABEL_MAPPING = HERE / "label_mapping.json"
THRESHOLDS = HERE / "thresholds.json"
CALIBRATION = HERE / "calibration.json"
MAX_UPLOAD_MB = int(os.environ.get("CFP9_MAX_UPLOAD_MB", "20"))
EXPECTED_SHA256 = os.environ.get(
    "CFP9_CHECKPOINT_SHA256",
    "083a529a90c99723df0f1c49847894ebcb51cc9f837135061a72de19c8995137",
)

LABELS = [
    "normal",
    "dr",
    "glaucoma",
    "csc",
    "disc_edema",
    "macular_scar",
    "myopia",
    "retinal_det",
    "retinitis_pig",
]
LABEL_ZH = {
    "normal": "正常眼底",
    "dr": "糖尿病视网膜病变",
    "glaucoma": "青光眼",
    "csc": "中心性浆液性脉络膜视网膜病变",
    "disc_edema": "视盘水肿",
    "macular_scar": "黄斑瘢痕",
    "myopia": "近视性眼底改变",
    "retinal_det": "视网膜脱离",
    "retinitis_pig": "视网膜色素变性",
}
EXPLORATORY = {"csc"}


class CFP9Head(nn.Module):
    def __init__(self, dim: int = 1024, hidden: int = 1024, n: int = 9, p: float = 0.3) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.LayerNorm(dim),
            nn.Linear(dim, hidden),
            nn.GELU(),
            nn.Dropout(p),
            nn.Linear(hidden, n),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


def _attach_forward(base: nn.Module) -> None:
    import types

    def _forward(self, x):
        f = self.forward_head(self.forward_features(x), pre_logits=True)
        if f.ndim == 3:
            f = f.squeeze(1)
        return self.head(F.normalize(f.float(), dim=1))

    base.forward = types.MethodType(_forward, base)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sigmoid(x: float) -> float:
    x = max(min(float(x), 60.0), -60.0)
    return 1.0 / (1.0 + math.exp(-x))


def crop_fundus(img: np.ndarray) -> np.ndarray:
    """Training-compatible AutoMorph fallback: largest FOV contour + 2% margin."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = (gray > 10).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    crop, coverage = img, 0.0
    if contours:
        contour = max(contours, key=cv2.contourArea)
        x, y, cw, ch = cv2.boundingRect(contour)
        mx, my = int(0.02 * w), int(0.02 * h)
        x0, y0 = max(0, x - mx), max(0, y - my)
        x1, y1 = min(w, x + cw + mx), min(h, y + ch + my)
        crop = img[y0:y1, x0:x1]
        area = crop.shape[0] * crop.shape[1]
        coverage = float(cv2.contourArea(contour) / area) if area else 0.0
    if crop.size == 0 or coverage < 0.30:
        side = min(h, w)
        y0, x0 = (h - side) // 2, (w - side) // 2
        crop = img[y0:y0 + side, x0:x0 + side]
    return cv2.resize(crop, (256, 256), interpolation=cv2.INTER_CUBIC)


def _transform() -> transforms.Compose:
    return transforms.Compose(
        [
            transforms.Resize(256, interpolation=transforms.InterpolationMode.BICUBIC),
            transforms.CenterCrop(224),
            transforms.ToTensor(),
            transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)),
        ]
    )


class CFP9Predictor:
    def __init__(self, device: str | None = None, verify_hash: bool = True) -> None:
        if not CHECKPOINT.is_file():
            raise FileNotFoundError(f"checkpoint not found: {CHECKPOINT}")
        if not (RETFOUND_DIR / "models_vit.py").is_file():
            raise FileNotFoundError(f"RETFound model code not found: {RETFOUND_DIR}")

        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.lock = threading.Lock()
        self.labels = list(json.loads(LABEL_MAPPING.read_text(encoding="utf-8"))["labels"])
        if self.labels != LABELS:
            raise ValueError(f"label mapping mismatch: {self.labels} != {LABELS}")
        self.thresholds = json.loads(THRESHOLDS.read_text(encoding="utf-8"))["models"][MODEL_KEY]
        self.calibration = json.loads(CALIBRATION.read_text(encoding="utf-8"))["models"][MODEL_KEY]

        actual_sha = _sha256(CHECKPOINT) if verify_hash else EXPECTED_SHA256
        if verify_hash and actual_sha.lower() != EXPECTED_SHA256.lower():
            raise ValueError(
                f"checkpoint SHA256 mismatch: {actual_sha} != expected {EXPECTED_SHA256}"
            )
        self.checkpoint_sha256 = actual_sha

        sys.path.insert(0, str(RETFOUND_DIR))
        from models_vit import RETFound_mae  # type: ignore

        ckpt = torch.load(CHECKPOINT, map_location="cpu", weights_only=False, mmap=True)
        if list(ckpt.get("labels", [])) != LABELS:
            raise ValueError("checkpoint label order does not match the platform contract")
        cfg = ckpt.get("config", {})
        base = RETFound_mae(global_pool=True, num_classes=0, img_size=224, drop_path_rate=0.0)
        base.head = CFP9Head(
            dim=1024,
            hidden=int(cfg.get("hidden", 1024)),
            n=len(LABELS),
            p=float(cfg.get("dropout", 0.3)),
        )
        if "model" not in ckpt:
            raise ValueError("expected a full Stage 2 checkpoint with key 'model'")
        base.load_state_dict(ckpt["model"], strict=True)
        _attach_forward(base)
        self.model = base.to(self.device).eval()
        self.checkpoint_epoch = ckpt.get("epoch")
        self.manifest_sha256 = ckpt.get("manifest_sha256")
        self.tf = _transform()

    def health(self) -> dict:
        cuda_name = None
        if self.device.type == "cuda":
            cuda_name = torch.cuda.get_device_name(self.device)
        return {
            "status": "ok",
            "model_loaded": True,
            "device": str(self.device),
            "cuda_device": cuda_name,
            "model_name": "CFP9-RETFound-Stage2",
            "model_version": "cfp9-v1-stage2-seed42",
            "model_key": MODEL_KEY,
            "checkpoint": str(CHECKPOINT.relative_to(HERE)),
            "checkpoint_sha256": self.checkpoint_sha256,
            "checkpoint_epoch": self.checkpoint_epoch,
            "manifest_sha256": self.manifest_sha256,
            "labels": self.labels,
            "exploratory": sorted(EXPLORATORY),
            "threshold_source": "validation split, specificity=0.90",
            "calibration_source": "validation split, per-label temperature scaling",
        }

    def predict(self, image_bytes: bytes) -> dict:
        if not image_bytes:
            raise ValueError("empty image")
        if len(image_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
            raise ValueError(f"image exceeds {MAX_UPLOAD_MB} MB")
        raw = np.frombuffer(image_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("cannot decode image; expected JPG or PNG")
        bgr = crop_fundus(bgr)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        x = self.tf(Image.fromarray(rgb)).unsqueeze(0).to(self.device)

        with self.lock, torch.inference_mode():
            with torch.autocast(
                device_type=self.device.type,
                dtype=torch.bfloat16,
                enabled=self.device.type == "cuda",
            ):
                logits = self.model(x).float().cpu().numpy()[0]

        label_results = []
        positive_labels = []
        scores = {}
        for i, code in enumerate(LABELS):
            logit = float(logits[i])
            threshold = float(self.thresholds[code]["threshold"])
            temperature = float(self.calibration.get(code, 1.0))
            p_raw = _sigmoid(logit)
            p_cal = _sigmoid(logit / temperature)
            positive = bool(logit > threshold)
            item = {
                "code": code,
                "label": LABEL_ZH[code],
                "raw_logit": logit,
                "probability": p_raw,
                "calibrated_probability": p_cal,
                "threshold_logit": threshold,
                "threshold_probability": _sigmoid(threshold),
                "positive": positive,
                "exploratory": code in EXPLORATORY,
            }
            label_results.append(item)
            scores[code] = p_cal
            if positive:
                positive_labels.append(code)

        disease = [x for x in label_results if x["positive"] and x["code"] != "normal"]
        if len(disease) == 1:
            summary_code = disease[0]["code"]
            summary_label = disease[0]["label"]
        elif len(disease) > 1:
            summary_code = "multiple_findings"
            summary_label = "检出多个阳性标签：" + "、".join(x["label"] for x in disease)
        elif any(x["positive"] and x["code"] == "normal" for x in label_results):
            summary_code = "normal"
            summary_label = LABEL_ZH["normal"]
        else:
            summary_code = "no_positive_finding"
            summary_label = "未检出阈值以上标签"

        return {
            "task_type": "multi_label",
            "model_name": "CFP9-RETFound-Stage2",
            "model_version": "cfp9-v1-stage2-seed42",
            "checkpoint_epoch": self.checkpoint_epoch,
            "checkpoint_sha256": self.checkpoint_sha256,
            "manifest_sha256": self.manifest_sha256,
            "summary": {
                "class_code": summary_code,
                "class_label": summary_label,
                "positive_labels": positive_labels,
                "positive_count": len(positive_labels),
            },
            "labels": label_results,
            "positive_labels": positive_labels,
            "class_scores": scores,
            "score": max(scores.values()) if scores else None,
            "score_meaning": (
                "9 个标签独立输出；score 为最高校准概率，仅用于展示，"
                "不是整体患病概率，也不用于阈值判定"
            ),
            "decision_rule": "positive = raw_logit > threshold_logit",
            "is_mock": False,
            "notes": [
                "研究用途，不构成临床诊断。",
                "阈值与温度校准仅来自验证集，未使用 test 或 IDRID official holdout 调整。",
                "csc 为 exploratory 标签，稀有标签阈值估计不稳定。",
                "IDRID train/val 已参与训练；只有官方 test 103 张是 holdout，"
                "不能表述为严格 unseen-dataset external validation。",
            ],
        }


def create_app(predictor: CFP9Predictor | None = None, preload: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.predictor is None and preload:
            app.state.predictor = CFP9Predictor()
        yield

    app = FastAPI(
        title="CFP-9 RETFound inference service",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.predictor = predictor

    @app.get("/health")
    def health() -> dict:
        p = app.state.predictor
        if p is None:
            return {"status": "starting", "model_loaded": False}
        return p.health()

    @app.get("/v1/health")
    def health_v1() -> dict:
        return health()

    @app.post("/v1/predict")
    async def predict(image: UploadFile = File(...), eye_side: str = Form("unknown")) -> dict:
        p = app.state.predictor
        if p is None:
            raise HTTPException(status_code=503, detail="model not loaded")
        data = await image.read()
        try:
            result = p.predict(data)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"inference failed: {type(exc).__name__}") from exc
        result["eye_side"] = eye_side
        return result

    return app


app = create_app()

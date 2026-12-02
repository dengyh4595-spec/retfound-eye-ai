"""Grad-CAM service tests: structure, mapping, volume, quality gate, real parity & vram."""

from __future__ import annotations

import base64
import time
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import torch

from model_service.gradcam import CropMeta, GradCamExplainer

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "data" / "smoke_fundus.jpg"
CODES = [
    "normal", "dr", "glaucoma", "csc", "disc_edema",
    "macular_scar", "myopia", "retinal_det", "retinitis_pig",
]


def test_import_smoke_and_numpy():
    from pytorch_grad_cam import GradCAM
    from pytorch_grad_cam.utils.image import show_cam_on_image

    assert GradCAM is not None and show_cam_on_image is not None
    print("numpy", np.__version__)
    assert np.__version__ == "1.26.4"


def test_reshape_14x14():
    out = GradCamExplainer.reshape_transform(torch.randn(2, 197, 1024))
    assert tuple(out.shape) == (2, 1024, 14, 14)
    assert out.dtype == torch.float32


def _labels():
    pos = {"dr": 0.9, "glaucoma": 0.8, "csc": 0.7, "myopia": 0.6}
    return [
        {"code": c, "positive": c in pos, "calibrated_probability": pos.get(c, 0.1)}
        for c in CODES
    ]


def test_select_top3():
    labels = _labels()
    idx = GradCamExplainer.select_targets(labels, 3)
    assert len(idx) == 3
    assert [labels[i]["code"] for i in idx] == ["dr", "glaucoma", "csc"]
    cals = [labels[i]["calibrated_probability"] for i in idx]
    assert cals == sorted(cals, reverse=True)


def test_no_positive_returns_empty():
    labels = [{"code": c, "positive": False, "calibrated_probability": 0.1} for c in CODES]
    assert GradCamExplainer.select_targets(labels, 3) == []


def test_mapping_boundary_full_and_offsets():
    cam = np.random.rand(224, 224).astype(np.float32)
    meta = CropMeta(orig_h=512, orig_w=768, x0=0, y0=0, x1=768, y1=512, crop_hw=(768, 512))
    mask = GradCamExplainer.cam_to_canvas(cam, meta)
    assert mask.shape == (512, 768)
    assert float(mask[:, :40].max()) == 0.0
    assert float(mask[:, -40:].max()) == 0.0
    assert float(mask[200:300, 300:500].max()) > 0.0

    meta2 = CropMeta(orig_h=400, orig_w=600, x0=100, y0=50, x1=400, y1=300, crop_hw=(300, 250))
    mask2 = GradCamExplainer.cam_to_canvas(cam, meta2)
    assert mask2.shape == (400, 600)
    assert float(mask2[:40, :].max()) == 0.0
    assert float(mask2[:, :80].max()) == 0.0


def test_encode_volume():
    mask = np.random.rand(1024, 1400).astype(np.float32)
    data, w, h = GradCamExplainer.encode_png(mask, 768, 400 * 1024)
    assert max(w, h) <= 768
    assert len(data) <= 400 * 1024
    from PIL import Image

    im = Image.open(BytesIO(data))
    assert im.size == (w, h)
    assert im.mode == "RGBA"


def test_constant_cam_fails_g2():
    cam = np.full((14, 14), 0.5, dtype=np.float32)
    q = GradCamExplainer.evaluate_cam_quality(cam, grad_abs_mean=1.0)
    assert q.g1_nonzero is True
    assert q.g2_not_flat is False
    assert q.passed is False
    print("constant cam -> g1=%s g2=%s g3=%s" % (q.g1_nonzero, q.g2_not_flat, q.g3_structured))


def test_noise_cam_fails_g3():
    rng = np.random.default_rng(2024)
    cam = rng.random((14, 14)).astype(np.float32)
    q = GradCamExplainer.evaluate_cam_quality(cam, grad_abs_mean=1.0)
    assert q.g1_nonzero is True
    assert q.g2_not_flat is True
    assert q.g3_structured is False
    assert q.passed is False
    print(
        "noise cam -> norm_std=%.4f neighbor_corr=%.4f" % (q.norm_std, q.neighbor_corr)
    )


@pytest.fixture(scope="session")
def predictor():
    from model_service.main import CFP9Predictor

    return CFP9Predictor()


def _sample_bytes() -> bytes:
    assert SAMPLE.is_file(), f"missing sample: {SAMPLE}"
    return SAMPLE.read_bytes()


def test_real_parity(predictor):
    pred = predictor.predict(_sample_bytes())
    ex = predictor.explain(_sample_bytes(), max_cams=3)
    pred_logits = [x["raw_logit"] for x in pred["labels"]]
    ex_logits = [x["raw_logit"] for x in ex["labels"]]
    assert len(ex_logits) == 9
    assert np.allclose(pred_logits, ex_logits, rtol=1e-4, atol=1e-5), (pred_logits, ex_logits)
    print("parity_logits_equal", True)


def test_real_image_cam_stats(predictor):
    ex = predictor.explain(_sample_bytes(), max_cams=3)
    print("status", ex["status"], "reason", ex["reason"], "n_heatmaps", len(ex["heatmaps"]))
    assert ex["status"] == "ok"
    assert len(ex["heatmaps"]) >= 1
    for hm in ex["heatmaps"]:
        m = hm["meta"]
        print(
            "%s | prob=%.4f | raw_mean=%.6f | raw_std=%.6f | raw_range=%.6f | "
            "norm_std=%.4f | neighbor_corr=%.4f | %.1fms | %s"
            % (
                hm["label"], hm["probability"], m["raw_mean"], m["raw_std"],
                m["raw_range"], m["norm_std"], m["neighbor_corr"], m["elapsed_ms"],
                "PASS",
            )
        )
        # G1 非全黑
        assert m["cam_max"] > 0 and m["grad_abs_mean"] > 0, f"{hm['label']} G1 fail"
        # G2 不是平坦图
        assert m["norm_std"] >= 0.05, f"{hm['label']} G2 fail: {m['norm_std']}"
        # G3 有空间结构，不是噪声
        assert m["neighbor_corr"] >= 0.30, f"{hm['label']} G3 fail: {m['neighbor_corr']}"


def test_real_volume(predictor):
    ex = predictor.explain(_sample_bytes(), max_cams=3)
    total = 0
    for hm in ex["heatmaps"]:
        raw = base64.b64decode(hm["png_base64"])
        assert max(hm["width"], hm["height"]) <= 768
        assert len(raw) <= 400 * 1024
        total += len(hm["png_base64"])
    assert total <= 2 * 1024 * 1024
    print("heatmaps_b64_total_bytes", total)


def test_peak_vram_three_labels(predictor):
    if not torch.cuda.is_available():
        pytest.skip("no cuda")
    img = _sample_bytes()
    orig = predictor.thresholds
    try:
        predictor.thresholds = {c: {"threshold": -999.0} for c in predictor.labels}
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        base = torch.cuda.memory_allocated()
        t0 = time.perf_counter()
        ex = predictor.explain(img, max_cams=3)
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - t0
        peak = torch.cuda.max_memory_allocated()
    finally:
        predictor.thresholds = orig
    delta_gb = (peak - base) / 1e9
    print(
        "n_heatmaps", len(ex["heatmaps"]),
        "peak_vram_gb=%.3f" % delta_gb,
        "elapsed_ms=%.1f" % (elapsed * 1000),
        "per_cam_ms=%.1f" % (elapsed * 1000 / max(1, len(ex["heatmaps"]))),
    )
    assert len(ex["heatmaps"]) == 3
    assert delta_gb < 3.0, f"peak vram {delta_gb:.3f} GB >= 3GB"
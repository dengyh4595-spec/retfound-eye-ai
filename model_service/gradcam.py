"""Grad-CAM for the CFP-9 multi-label RETFound service (inference only).

判定与排序口径（写死，勿改，必须与线上一致）：
- 是否出图：raw_logit > threshold_logit（与线上 decision_rule 完全一致），
  不用校准概率判阳性。
- 排序：calibrated_probability 降序，只决定展示顺序与 top-k 取舍，
  不参与是否阳性的判定。
- 温度缩放是单调变换，同一标签内排序不变；跨标签统一用校准概率排序可接受。

热力图质量门禁（每个 CAM 都要过，全部门禁实际值写入 meta 并打印）：
- G1 非全黑：cam_max > 0 且 mean(|grad|) > 0。唯一必须硬失败项，排除梯度断流、
  层挂错、全零 CAM。
- G2 不是平坦图：norm_std >= 0.05。全平图归一化后 std=0。
- G3 有空间结构、不是噪声：neighbor_corr >= 0.30。neighbor_corr 定义为 14×14 CAM
  拉平后，水平相邻对 cam[:, :-1] 与 cam[:, 1:] 的皮尔逊相关、垂直相邻对
  cam[:-1, :] 与 cam[1:, :] 的皮尔逊相关，两者取平均；真实 CAM 约 0.6~0.95，
  白噪声约 0。
- G4 标签有区分度（warning，不阻断）：打印 ≤3 张 CAM 两两相关系数，任意一对
  > 0.98 记 warning="cams_nearly_identical"，报告须如实记录，不掩盖。
- 判定“有没有内容”只看归一化后 norm_std，raw_std 仅作参考打印、不作门禁：
  CAM 原始幅值 = Σ(梯度权重 × 激活)，量级由当层梯度尺度决定，无物理意义。

其他约束：
- 挂载层运行时解析 model.blocks[-1].norm1（禁止写死深度），并断言 len(blocks)==24
  与 token 数==197；换 backbone 或加载异常时直接报错，绝不静默产出全黑 CAM。
- labels 用一次 inference_mode forward 取得（与在线 predict 一致，保证 parity）；
  每个标签的 CAM 各自独立 forward + backward(retain_graph=False)，算完立即释放，
  绝不跨标签保留计算图（8GB 显存实测只有这种逐标签释放的做法稳定）。
- 只做推理：model.eval()，不产生参数更新，不改动 optimizer 状态。
- 任何异常一律返回空 heatmaps + reason 枚举，禁止生成任何替代（mock）图。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image
from pytorch_grad_cam import GradCAM

NOTE = "Grad-CAM 表示模型关注区域，不是病灶分割，不能测量病灶面积。"

ALPHA_STRENGTH = 0.7

CROP_RESIZE_HW = (256, 256)
CROP_CENTER_CROP = 224
CROP_OFFSET = (CROP_RESIZE_HW[0] - CROP_CENTER_CROP) // 2  # = 16

ALLOWED_REASONS = {
    "no_positive_labels",
    "gradcam_oom",
    "gradcam_layer_missing",
    "gradcam_structure_mismatch",
    "image_too_small",
    "cam_all_zero",
    "cam_low_structure",
    "decode_error",
}


class GradCamFailure(Exception):
    """结构/前置条件不满足时抛出，携带 reason 枚举。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code if code in ALLOWED_REASONS else "gradcam_structure_mismatch"


@dataclass
class CropMeta:
    """crop_fundus 的裁剪元信息，全部使用原图坐标系。"""

    orig_h: int
    orig_w: int
    x0: int
    y0: int
    x1: int
    y1: int
    resize_hw: tuple[int, int] = CROP_RESIZE_HW
    crop_hw: tuple[int, int] = (0, 0)
    is_center_fallback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "orig_h": int(self.orig_h),
            "orig_w": int(self.orig_w),
            "x0": int(self.x0),
            "y0": int(self.y0),
            "x1": int(self.x1),
            "y1": int(self.y1),
            "resize_hw": [int(self.resize_hw[0]), int(self.resize_hw[1])],
            "crop_hw": [int(self.crop_hw[0]), int(self.crop_hw[1])],
            "is_center_fallback": bool(self.is_center_fallback),
        }


@dataclass
class CamQuality:
    """单张 CAM 的质量门禁结果与全部实际值（G1–G3 判定，G4 在调用方聚合）。"""

    raw_mean: float
    raw_std: float
    raw_range: float
    cam_max: float
    grad_abs_mean: float
    norm_std: float
    neighbor_corr: float
    g1_nonzero: bool
    g2_not_flat: bool
    g3_structured: bool

    @property
    def passed(self) -> bool:
        return self.g1_nonzero and self.g2_not_flat and self.g3_structured


@dataclass
class HeatmapItem:
    label: str
    label_zh: str
    probability: float
    calibrated_probability: float
    threshold_logit: float
    threshold_probability: float
    raw_logit: float
    exploratory: bool
    width: int
    height: int
    method: str
    note: str
    meta: dict[str, Any] = field(default_factory=dict)
    png_bytes: bytes = b""


@dataclass
class ExplainerResult:
    heatmaps: list[HeatmapItem] = field(default_factory=list)
    status: str = "missing"
    reason: str | None = None


class GradCamExplainer:
    """封装 Grad-CAM：labels 一次前向，逐标签各自前向+反向、算完即释放。"""

    def __init__(
        self,
        model: torch.nn.Module,
        device: torch.device,
        target_layer: torch.nn.Module | None = None,
        max_side: int = 768,
        max_bytes: int = 400 * 1024,
    ) -> None:
        self.model = model
        self.device = device
        self.max_side = int(max_side)
        self.max_bytes = int(max_bytes)
        self.target_layer = target_layer or self._resolve_target_layer()
        self._cam: GradCAM | None = None
        self._activations = None

    # ---------------------------------------------------------------- 结构解析
    def _resolve_target_layer(self) -> torch.nn.Module:
        model = self.model
        blocks = getattr(model, "blocks", None)
        if blocks is None or len(blocks) == 0:
            raise GradCamFailure("gradcam_layer_missing")
        if len(blocks) != 24:
            raise GradCamFailure("gradcam_structure_mismatch")
        pos_embed = getattr(model, "pos_embed", None)
        if pos_embed is None or pos_embed.shape[1] != 197:
            raise GradCamFailure("gradcam_structure_mismatch")
        norm1 = getattr(blocks[-1], "norm1", None)
        if norm1 is None:
            raise GradCamFailure("gradcam_layer_missing")
        return norm1

    # ---------------------------------------------------------------- reshape
    @staticmethod
    def reshape_transform(tensor: torch.Tensor) -> torch.Tensor:
        """[B,197,C]（含 CLS）→ 去 CLS → [B, C, 14, 14]；并转 fp32 供 numpy。"""
        if tensor.ndim == 3:
            tensor = tensor[:, 1:, :]
            b, n, c = tensor.shape
            side = int(round(n ** 0.5))
            if side * side != n:
                raise GradCamFailure("gradcam_structure_mismatch")
            tensor = tensor.reshape(b, side, side, c).permute(0, 3, 1, 2)
        return tensor.float()

    # ---------------------------------------------------------------- 生命周期
    def __enter__(self) -> "GradCamExplainer":
        self._cam = GradCAM(
            model=self.model,
            target_layers=[self.target_layer],
            reshape_transform=self.reshape_transform,
        )
        self._activations = self._cam.activations_and_grads
        return self

    def __exit__(self, exc_type, exc_value, exc_tb) -> None:
        try:
            if self._activations is not None:
                self._activations.release()
        finally:
            self._activations = None
            self._cam = None

    # ---------------------------------------------------------------- labels 前向
    def forward(self, x: torch.Tensor) -> np.ndarray:
        """inference_mode 前向，与在线 predict 完全同路径，用于 labels/parity。"""
        x = x.to(self.device)
        with torch.inference_mode():
            with torch.autocast(
                device_type=self.device.type,
                dtype=torch.bfloat16,
                enabled=(self.device.type == "cuda"),
            ):
                out = self.model(x)
        return out.float().detach().cpu().numpy()[0]

    # ---------------------------------------------------------------- 单标签 CAM
    def cam(self, x: torch.Tensor, label_index: int) -> tuple[np.ndarray, float] | None:
        """对单个标签独立 forward + backward(retain_graph=False)，算完即释放计算图。"""
        if self._activations is None:
            return None
        ag = self._activations
        ag.activations = []
        ag.gradients = []
        self.model.zero_grad(set_to_none=True)
        x = x.to(self.device)
        with torch.autocast(
            device_type=self.device.type,
            dtype=torch.bfloat16,
            enabled=(self.device.type == "cuda"),
        ):
            out = ag(x)
        if not ag.activations:
            return None
        out[0, label_index].backward(retain_graph=False)
        if not ag.gradients:
            return None
        grad = ag.gradients[0].float()
        grad_abs_mean = float(grad.abs().mean().item())
        grad_np = grad.cpu().numpy()
        act = ag.activations[0].float().cpu().numpy()
        weights = grad_np.mean(axis=(2, 3))  # [1, C]
        cam = (weights[:, :, None, None] * act).sum(axis=1)[0]  # [h, w]
        cam = np.maximum(cam, 0.0)
        return cam, grad_abs_mean

    # ---------------------------------------------------------------- 质量门禁
    @staticmethod
    def _pearson(a: np.ndarray, b: np.ndarray) -> float:
        a = a.ravel()
        b = b.ravel()
        if a.std() < 1e-12 or b.std() < 1e-12:
            return 0.0
        return float(np.corrcoef(a, b)[0, 1])

    @classmethod
    def neighbor_correlation(cls, cam: np.ndarray) -> float:
        """14×14 CAM 的水平/垂直相邻像素皮尔逊相关均值；白噪声≈0，真实 CAM≈0.6~0.95。"""
        c = np.asarray(cam, dtype=np.float64)
        h = cls._pearson(c[:, :-1], c[:, 1:])
        v = cls._pearson(c[:-1, :], c[1:, :])
        return float((h + v) / 2.0)

    @classmethod
    def evaluate_cam_quality(cls, cam: np.ndarray, grad_abs_mean: float) -> CamQuality:
        c = np.asarray(cam, dtype=np.float64)
        norm = cls._normalize_cam(np.asarray(cam, dtype=np.float32))
        cam_max = float(c.max())
        g1 = cam_max > 0.0 and float(grad_abs_mean) > 0.0
        norm_std = float(norm.std())
        g2 = norm_std >= 0.05
        ncorr = cls.neighbor_correlation(cam)
        g3 = ncorr >= 0.30
        return CamQuality(
            raw_mean=float(c.mean()),
            raw_std=float(c.std()),
            raw_range=float(c.max() - c.min()),
            cam_max=cam_max,
            grad_abs_mean=float(grad_abs_mean),
            norm_std=norm_std,
            neighbor_corr=ncorr,
            g1_nonzero=bool(g1),
            g2_not_flat=bool(g2),
            g3_structured=bool(g3),
        )

    # ---------------------------------------------------------------- 候选选择
    @staticmethod
    def select_targets(labels: list[dict[str, Any]], max_cams: int) -> list[int]:
        indices = [i for i, item in enumerate(labels) if item.get("positive")]
        indices.sort(
            key=lambda i: float(labels[i].get("calibrated_probability") or 0.0),
            reverse=True,
        )
        return indices[: max(0, int(max_cams))]

    # ---------------------------------------------------------------- 逆映射
    @staticmethod
    def _normalize_cam(cam: np.ndarray) -> np.ndarray:
        cmin, cmax = float(cam.min()), float(cam.max())
        if cmax - cmin <= 1e-8:
            return np.zeros(cam.shape, dtype=np.float32)
        return ((cam - cmin) / (cmax - cmin)).astype(np.float32)

    @staticmethod
    def cam_to_canvas(cam224: np.ndarray, crop_meta: CropMeta) -> np.ndarray:
        """224×224 CAM → 原图尺寸单通道 mask（float32，[0,1]）。

        映射：CAM 覆盖 crop(256) 的中心 224（左右各留 16px），
        再按 crop_w/256、crop_h/256 各自非等比缩放到 crop 原像素，
        最后加 (x0, y0) 回到原图坐标。
        """
        ow, oh = int(crop_meta.orig_w), int(crop_meta.orig_h)
        mask = np.zeros((oh, ow), dtype=np.float32)
        cw = int(crop_meta.x1) - int(crop_meta.x0)
        ch = int(crop_meta.y1) - int(crop_meta.y0)
        if cw <= 0 or ch <= 0 or ow <= 0 or oh <= 0:
            return mask
        rect_w = max(1, int(round(CROP_CENTER_CROP * cw / CROP_RESIZE_HW[0])))
        rect_h = max(1, int(round(CROP_CENTER_CROP * ch / CROP_RESIZE_HW[1])))
        ox = int(round(crop_meta.x0 + CROP_OFFSET * cw / CROP_RESIZE_HW[0]))
        oy = int(round(crop_meta.y0 + CROP_OFFSET * ch / CROP_RESIZE_HW[1]))
        cam_r = cv2.resize(cam224.astype(np.float32), (rect_w, rect_h), interpolation=cv2.INTER_LINEAR)
        x_lo, y_lo = max(0, ox), max(0, oy)
        x_hi, y_hi = min(ow, ox + rect_w), min(oh, oy + rect_h)
        if x_hi > x_lo and y_hi > y_lo:
            mask[y_lo:y_hi, x_lo:x_hi] = cam_r[y_lo - oy : y_hi - oy, x_lo - ox : x_hi - ox]
        return mask

    # ---------------------------------------------------------------- 编码
    @classmethod
    def encode_png(cls, mask: np.ndarray, max_side: int, max_bytes: int) -> tuple[bytes, int, int]:
        """mask(float[0,1]) → JET RGBA PNG，长边≤max_side，字节≤max_bytes。"""
        h, w = mask.shape
        long_side = max(h, w)
        scale = min(1.0, float(max_side) / float(long_side)) if long_side else 1.0
        ow = max(1, int(round(w * scale)))
        oh = max(1, int(round(h * scale)))
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
        m = cv2.resize(mask.astype(np.float32), (ow, oh), interpolation=interp)
        data = b""
        for _ in range(16):
            m8 = np.uint8(np.clip(m, 0.0, 1.0) * 255)
            jet_bgr = cv2.applyColorMap(m8, cv2.COLORMAP_JET)
            rgb = cv2.cvtColor(jet_bgr, cv2.COLOR_BGR2RGB)
            alpha = np.uint8(np.clip(m, 0.0, 1.0) * 255 * cls.alpha_strength_default)
            rgba = np.dstack([rgb, alpha])
            buf = BytesIO()
            Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)
            data = buf.getvalue()
            if len(data) <= max_bytes or max(m.shape) <= 64:
                return data, int(m.shape[1]), int(m.shape[0])
            m = cv2.resize(
                m,
                (max(1, int(m.shape[1] * 0.8)), max(1, int(m.shape[0] * 0.8))),
                interpolation=cv2.INTER_AREA,
            )
        return data, int(m.shape[1]), int(m.shape[0])

    alpha_strength_default = 0.7
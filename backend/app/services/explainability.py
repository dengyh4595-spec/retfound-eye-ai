"""图像解释服务适配器：多标签 Grad-CAM 热力图、结构指标。

- real：调用 model_service 的 /v1/explain，按其 labels 构造预测，并按标签组装
  多张热力图；默认只对「阳性且 calibrated_probability >= heatmap_display_min_prob」
  的标签出图，最多 gradcam_max_cams 张；不合成、不补位任何图。
- mock：仅在 allow_mock_artifacts=true 时生成模拟图；默认返回空并标注
  reason="mock_artifacts_disabled"，结构指标保留空对象（字段为 null）。
"""

from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.core.errors import AppError
from app.schemas import Artifact, ModuleState, ModuleStatus, Prediction, StructuralMetrics
from app.services.retfound import parse_prediction
from app.services.storage import StorageService
from app.utils import imaging

_IDENTITY_TRANSFORM = {
    "scale_x": 1.0,
    "scale_y": 1.0,
    "rotate_deg": 0.0,
    "translate_x": 0.0,
    "translate_y": 0.0,
}


def _bbox_transform(meta: dict) -> dict[str, float]:
    """从 heatmap.meta.crop_bbox 提取原图坐标，供前端按区域叠加。"""
    bbox = (meta or {}).get("crop_bbox") or {}
    out: dict[str, float] = {}
    for key in ("orig_w", "orig_h", "x0", "y0", "x1", "y1"):
        val = bbox.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out[key] = float(val)
    return out


class ExplainabilityService:
    def explain(
        self,
        image_path: Path,
        size: tuple[int, int],
        task_id: str,
        storage: StorageService,
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus, Prediction | None]:
        if settings.run_mode == "mock":
            return self._mock_explain(size, task_id, storage)
        return self._real_explain(image_path, size, task_id, storage)

    # ------------------------------------------------------------ mock
    def _mock_explain(
        self, size: tuple[int, int], task_id: str, storage: StorageService
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus, Prediction | None]:
        w, h = size
        metrics = StructuralMetrics(
            cup_disc_ratio=None,
            rim_area_ratio=None,
            is_mock=True,
            note="结构测量模块尚未接入，未生成任何杯盘比等测量值。",
        )

        if not settings.allow_mock_artifacts:
            status = ModuleStatus(
                name="explainability",
                status=ModuleState.not_integrated,
                message="未启用模拟图像产物；不生成热力图或分割图，结构测量未接入。",
                reason="mock_artifacts_disabled",
            )
            return [], metrics, status, None

        artifacts: list[Artifact] = []

        # 模拟热力图
        heat_id = f"{task_id}-heatmap"
        heat_name = f"{task_id}_{heat_id}.png"
        heat_bytes_path = storage.path("artifacts", heat_name)
        imaging.generate_heatmap(size, heat_bytes_path)
        artifacts.append(
            Artifact(
                id=heat_id,
                type="heatmap",
                access_path=f"{settings.api_prefix}/analyses/{task_id}/artifacts/{heat_id}",
                width=w,
                height=h,
                align="same_canvas_as_original",
                transform=dict(_IDENTITY_TRANSFORM),
                method="Pillow 合成渐变叠加（规则生成的模拟热力图，仅用于界面演示）",
                is_mock=True,
                note="模拟热力图，仅用于界面演示，不代表模型真实关注区域。",
            )
        )

        # 模拟分割叠加
        seg_id = f"{task_id}-segmentation"
        seg_name = f"{task_id}_{seg_id}.png"
        seg_path = storage.path("artifacts", seg_name)
        imaging.generate_segmentation(size, seg_path)
        artifacts.append(
            Artifact(
                id=seg_id,
                type="segmentation",
                access_path=f"{settings.api_prefix}/analyses/{task_id}/artifacts/{seg_id}",
                width=w,
                height=h,
                align="same_canvas_as_original",
                transform=dict(_IDENTITY_TRANSFORM),
                method="Pillow 绘制环形叠加（规则生成的模拟分割，仅用于界面演示）",
                is_mock=True,
                note="模拟分割轮廓，仅用于界面演示，不是真实分割结果。",
            )
        )

        status = ModuleStatus(
            name="explainability",
            status=ModuleState.mock,
            message="热力图/分割图为模拟结果（仅界面演示）；结构测量模块未接入。",
        )
        return artifacts, metrics, status, None

    # ------------------------------------------------------------ real
    def _real_explain(
        self,
        image_path: Path,
        size: tuple[int, int],
        task_id: str,
        storage: StorageService,
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus, Prediction | None]:
        if not settings.explainability_base_url:
            raise AppError(
                "service_not_configured",
                "RUN_MODE=real 但未配置 EXPLAINABILITY_BASE_URL，无法执行图像解释，已中止。",
                status_code=503,
            )
        import base64

        import httpx

        url = settings.explainability_base_url.rstrip("/") + "/v1/explain"
        headers = {}
        if settings.explainability_api_key:
            headers["Authorization"] = f"Bearer {settings.explainability_api_key}"
        try:
            with open(image_path, "rb") as f:
                resp = httpx.post(
                    url,
                    files={"image": (image_path.name, f, "image/jpeg")},
                    headers=headers,
                    timeout=settings.real_service_timeout,
                )
            resp.raise_for_status()
            body = resp.json()
        except httpx.TimeoutException as exc:
            raise AppError("explain_service_timeout", "图像解释服务超时。", 504) from exc
        except Exception as exc:
            raise AppError(
                "explain_service_failed",
                f"图像解释服务调用失败：{type(exc).__name__}",
                status_code=502,
            ) from exc

        try:
            prediction = parse_prediction(body)
        except (KeyError, TypeError, ValueError) as exc:
            raise AppError(
                "explain_service_invalid",
                "图像解释服务返回的标签结构不符合 CFP-9 协议。",
                502,
            ) from exc

        positive_map = {item.code: item.positive for item in prediction.labels}
        exploratory_map = {item.code: item.exploratory for item in prediction.labels}

        w, h = size
        artifacts: list[Artifact] = []
        cap = max(0, int(settings.gradcam_max_cams))
        min_prob = float(settings.heatmap_display_min_prob)
        for hm in body.get("heatmaps") or []:
            if len(artifacts) >= cap:
                break
            label = str(hm.get("label") or "")
            if not label or not positive_map.get(label):
                continue
            calibrated = hm.get("calibrated_probability")
            if calibrated is None or float(calibrated) < min_prob:
                continue
            b64 = hm.get("png_base64")
            if not b64:
                continue

            art_id = f"{task_id}-heatmap-{label}"
            name = f"{task_id}_{art_id}.png"
            try:
                storage.path("artifacts", name).write_bytes(base64.b64decode(b64))
            except Exception as exc:
                raise AppError(
                    "explain_service_invalid", "图像解释服务返回的图像数据无法解析。", 502
                ) from exc

            meta = hm.get("meta") or {}
            note_value = hm.get("note")
            label_zh_value = hm.get("label_zh")
            method_value = hm.get("method")
            artifacts.append(
                Artifact(
                    id=art_id,
                    type="heatmap",
                    access_path=f"{settings.api_prefix}/analyses/{task_id}/artifacts/{art_id}",
                    width=int(hm.get("width") or w),
                    height=int(hm.get("height") or h),
                    align="same_canvas_as_original",
                    transform=_bbox_transform(hm.get("meta") or {}),
                    method="Grad-CAM",
                    is_mock=False,
                    note=str(note_value) if note_value else None,
                    label=label,
                    label_zh=str(label_zh_value) if label_zh_value else None,
                    probability=hm.get("probability"),
                    calibrated_probability=calibrated,
                    threshold_probability=hm.get("threshold_probability"),
                    exploratory=bool(
                        hm.get("exploratory", exploratory_map.get(label, label == "csc"))
                    ),
                    method_detail=str(method_value) if method_value else None,
                    cam_norm_std=meta.get("norm_std"),
                    neighbor_corr=meta.get("neighbor_corr"),
                )
            )

        if artifacts:
            status = ModuleStatus(
                name="explainability",
                status=ModuleState.ok,
                message=f"真实 Grad-CAM 已生成 {len(artifacts)} 张热力图。",
            )
        else:
            reason = str(body.get("reason") or "no_heatmap_rendered")
            status = ModuleStatus(
                name="explainability",
                status=ModuleState.missing,
                message=f"未生成热力图：{reason}。",
                reason=reason,
            )
        metrics = StructuralMetrics(
            available=False,
            cup_disc_ratio=None,
            rim_area_ratio=None,
            is_mock=False,
            note="结构测量模块尚未接入，未生成杯盘比等测量值。",
        )
        return artifacts, metrics, status, prediction

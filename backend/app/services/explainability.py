"""图像解释服务适配器：热力图、分割图、结构指标。

- mock：用 Pillow 合成与原始图像同尺寸对齐的模拟热力图/分割图（仅供界面演示），
  结构指标返回 null（测量模块未接入），绝不生成虚假测量值。
- real：调用约定协议；未配置端点时明确报错。
"""

from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.core.errors import AppError
from app.schemas import Artifact, ModuleState, ModuleStatus, StructuralMetrics
from app.services.storage import StorageService
from app.utils import imaging

_IDENTITY_TRANSFORM = {
    "scale_x": 1.0,
    "scale_y": 1.0,
    "rotate_deg": 0.0,
    "translate_x": 0.0,
    "translate_y": 0.0,
}


class ExplainabilityService:
    def explain(
        self,
        image_path: Path,
        size: tuple[int, int],
        task_id: str,
        storage: StorageService,
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus]:
        if settings.run_mode == "mock":
            return self._mock_explain(size, task_id, storage)
        return self._real_explain(image_path, size, task_id, storage)

    # ------------------------------------------------------------ mock
    def _mock_explain(
        self, size: tuple[int, int], task_id: str, storage: StorageService
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus]:
        w, h = size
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

        metrics = StructuralMetrics(
            cup_disc_ratio=None,
            rim_area_ratio=None,
            is_mock=True,
            note="结构测量模块尚未接入，未生成任何杯盘比等测量值。",
        )
        status = ModuleStatus(
            name="explainability",
            status=ModuleState.mock,
            message="热力图/分割图为模拟结果（仅界面演示）；结构测量模块未接入。",
        )
        return artifacts, metrics, status

    # ------------------------------------------------------------ real
    def _real_explain(
        self,
        image_path: Path,
        size: tuple[int, int],
        task_id: str,
        storage: StorageService,
    ) -> tuple[list[Artifact], StructuralMetrics | None, ModuleStatus]:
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

        w, h = size
        artifacts: list[Artifact] = []
        for kind in ("heatmap", "segmentation"):
            b64 = body.get(f"{kind}_png_base64")
            if not b64:
                continue
            art_id = f"{task_id}-{kind}"
            name = f"{task_id}_{art_id}.png"
            try:
                storage.path("artifacts", name).write_bytes(base64.b64decode(b64))
            except Exception as exc:
                raise AppError("explain_service_invalid", "图像解释服务返回的图像数据无法解析。", 502) from exc
            artifacts.append(
                Artifact(
                    id=art_id,
                    type=kind,  # type: ignore[arg-type]
                    access_path=f"{settings.api_prefix}/analyses/{task_id}/artifacts/{art_id}",
                    width=int(body.get("width", w)),
                    height=int(body.get("height", h)),
                    align="same_canvas_as_original",
                    transform=body.get("transform", dict(_IDENTITY_TRANSFORM)),
                    method=str(body.get("method", "真实图像解释服务")),
                    is_mock=False,
                    note=body.get("note"),
                )
            )

        raw_metrics = body.get("metrics") or {}
        metrics = StructuralMetrics(
            cup_disc_ratio=raw_metrics.get("cup_disc_ratio"),
            rim_area_ratio=raw_metrics.get("rim_area_ratio"),
            is_mock=False,
            note=raw_metrics.get("note"),
        )
        status = ModuleStatus(name="explainability", status=ModuleState.ok, message="真实图像解释服务已接入。")
        return artifacts, metrics, status

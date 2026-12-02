"""图像质量检查服务。

第一版未接入真实质量模型，始终返回 not_integrated，绝不冒充已完成质量验证。
"""

from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.schemas import ModuleState, QualityResult


class ImageQualityService:
    def analyze(self, image_path: Path) -> QualityResult:
        # 预留真实接口：若接入质量模型，此处调用并返回真实质量指标。
        return QualityResult(
            status=ModuleState.not_integrated,
            message="图像质量检查模块尚未接入，本次未做质量评估。",
            metrics=None,
            is_mock=(settings.run_mode == "mock"),
        )

"""健康检查接口（公开，不涉及敏感信息）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.config import settings
from app.models import utcnow
from app.schemas import HealthOut, RunMode

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    return HealthOut(
        status="ok",
        app=settings.app_name,
        run_mode=RunMode(settings.run_mode),
        worker_enabled=settings.worker_enabled,
        time=utcnow(),
    )

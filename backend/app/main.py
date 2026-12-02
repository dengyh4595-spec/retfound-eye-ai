"""FastAPI 应用入口。

启动流程：建表(create_all) → 生成示例报告(mock) → 启动后台工作器。
生产环境建议使用 Alembic 迁移管理表结构（见 alembic/）。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401  确保模型注册到 Base.metadata
from app.api import routes_analyses, routes_health, routes_images
from app.config import PROJECT_ROOT, settings
from app.core.errors import AppError, register_exception_handlers
from app.database import Base, SessionLocal, engine
from app.services.seed import ensure_example
from app.worker import worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("tongzhi.main")


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if getattr(settings, "_explain_url_fallback", False):
        logger.info(
            "explainability_base_url 未配置，已回退到 retfound_base_url=%s",
            settings.retfound_base_url,
        )
    init_db()
    db = SessionLocal()
    try:
        ensure_example(db)
    except Exception:  # noqa: BLE001
        logger.exception("初始化示例数据失败（不影响主流程）")
    finally:
        db.close()

    if settings.worker_enabled:
        worker.start()
    try:
        yield
    finally:
        if settings.worker_enabled:
            worker.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "眼底多病辅助筛查与证据可视化平台（CFP-9 多标签）。\n\n"
        "mock 模式为固定演示输出；real 模式调用本地 CFP-9 模型服务。"
        "两种模式均仅供研究用途，不构成临床诊断。"
        "访问受演示口令保护，请在请求头 Authorization: Bearer <token> 或 ?token= 中提供。"
    ),
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

register_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_health.router, prefix=settings.api_prefix)
app.include_router(routes_images.router, prefix=settings.api_prefix)
app.include_router(routes_analyses.router, prefix=settings.api_prefix)


# ---------------------------------------------------------------- 前端静态资源（可选）
# 若存在前端构建产物（frontend/dist），由后端同源托管，便于单端口预览与部署。
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

if FRONTEND_DIST.exists():
    _assets = FRONTEND_DIST / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api"):
            raise AppError("not_found", "接口不存在。", 404)
        candidate = FRONTEND_DIST / full_path
        try:
            resolved = candidate.resolve()
            if full_path and resolved.is_file() and FRONTEND_DIST.resolve() in resolved.parents:
                return FileResponse(resolved)
        except (OSError, ValueError):
            pass
        return FileResponse(FRONTEND_DIST / "index.html")
else:

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "name": settings.app_name,
            "docs": "/api/docs",
            "health": f"{settings.api_prefix}/health",
            "note": "前端尚未构建（frontend/dist 不存在），请使用 Vite 开发服务器或先构建前端。",
        }

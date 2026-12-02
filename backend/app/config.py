"""应用配置：统一从环境变量 / .env 读取。

设计要点：
- RUN_MODE 仅允许 mock / real；real 模式未配置真实服务时由适配器显式报错，
  绝不静默回退到 mock。
- 所有密钥仅通过后端环境变量读取，不写入前端或代码仓库。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> backend/app -> backend -> tongzhi
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 应用 ----
    app_name: str = "瞳知 · 眼底多病辅助筛查与证据可视化平台"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    run_mode: str = "mock"  # mock | real

    # ---- 数据库 ----
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'app.db').as_posix()}"

    # ---- 存储 ----
    storage_backend: str = "local"  # local | obs
    storage_local_dir: Path = PROJECT_ROOT / "data"

    # ---- 上传限制 ----
    max_upload_mb: int = 20
    max_image_pixels: int = 40_000_000

    # ---- 访问保护 ----
    demo_access_token: str = "tongzhi-demo"
    enable_access_control: bool = True

    # ---- 分页 ----
    default_page_size: int = 10
    max_page_size: int = 50

    # ---- 后台工作器 ----
    worker_enabled: bool = True
    worker_poll_interval: float = 1.0
    worker_concurrency: int = 1  # 单实例串行

    # ---- CORS（逗号分隔字符串，避免 JSON 解析坑）----
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---- 模型元信息 ----
    model_name: str = "CFP9-RETFound-Stage2"
    model_version: str = "cfp9-v1-stage2-seed42"

    # ---- 真实服务端点（real 模式必填）----
    retfound_base_url: str | None = None
    retfound_api_key: str | None = None
    explainability_base_url: str | None = None
    explainability_api_key: str | None = None
    knowledge_base_url: str | None = None
    knowledge_api_key: str | None = None
    report_base_url: str | None = None
    report_api_key: str | None = None
    real_service_timeout: float = 30.0

    @field_validator("run_mode")
    @classmethod
    def _validate_run_mode(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("mock", "real"):
            raise ValueError("RUN_MODE 只能是 'mock' 或 'real'")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_dir(self) -> Path:
        return Path(self.storage_local_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

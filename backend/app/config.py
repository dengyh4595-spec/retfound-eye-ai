"""应用配置：统一从环境变量 / .env 读取。

设计要点：
- RUN_MODE 仅允许 mock / real；real 模式未配置真实服务时由适配器显式报错，
  绝不静默回退到 mock。
- 所有密钥仅通过后端环境变量读取，不写入前端或代码仓库。
- 解释服务（/v1/explain）与分类服务（/v1/predict）由同一个 model_service 提供，
  因此 EXPLAINABILITY_BASE_URL 未配置时回退到 RETFOUND_BASE_URL；知识/报告是
  独立服务，不做该回退。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import PrivateAttr, field_validator, model_validator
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

    # 记录是否发生了 explainability → retfound 的地址回退，供启动日志使用。
    _explain_url_fallback: bool = PrivateAttr(default=False)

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

    # ---- 图像解释 ----
    explain_enabled: bool = True
    # mock 模式是否允许生成模拟热力图/分割图；默认关闭，真实产物优先。
    allow_mock_artifacts: bool = False
    # 最多渲染几张热力图（与 model_service top-3 对齐）。
    gradcam_max_cams: int = 3
    # 只决定是否渲染热力图：calibrated_probability < 该值的标签不出图。
    # 不参与阳性判定，也不写入 thresholds.json。
    heatmap_display_min_prob: float = 0.15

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

    # ---- LLM 报告（华为云 MaaS，OpenAI 兼容）----
    # API Key 只能来自环境变量/.env，绝不写入代码或仓库。
    maas_api_key: str | None = None
    maas_base_url: str = "https://api.modelarts-maas.com/v2"
    maas_model: str = "deepseek-v4.1-flash-1017"
    # 推理模型实测 24–40s，偶发更高，60s 会误判超时。
    maas_timeout: float = 90.0
    # 推理模型思考会消耗 token 预算，2000 不够（实测会 finish_reason=length 截断）。
    maas_max_tokens: int = 6000
    maas_temperature: float = 0.1
    llm_report_enabled: bool = True

    @field_validator("run_mode")
    @classmethod
    def _validate_run_mode(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("mock", "real"):
            raise ValueError("RUN_MODE 只能是 'mock' 或 'real'")
        return v

    @model_validator(mode="after")
    def _fallback_explain_url(self) -> "Settings":
        """EXPLAINABILITY_BASE_URL 为空时回退到 RETFOUND_BASE_URL。

        只回退地址，不改变行为：两者都为空时仍保持未配置（real 下由适配器
        抛出 service_not_configured → missing）。显式设置以显式值为准。
        """
        if not self.explainability_base_url and self.retfound_base_url:
            self.explainability_base_url = self.retfound_base_url
            self._explain_url_fallback = True
        return self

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

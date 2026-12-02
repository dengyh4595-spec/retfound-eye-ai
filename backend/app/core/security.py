"""演示访问保护。

- 所有 /api/v1 业务接口与图片/结果文件接口使用同一套口令校验。
- 支持 Authorization: Bearer <token> 或 ?token=<token>（供 <img> 标签加载受控资源）。
- 使用常量时间比较，避免时序侧信道。演示口令来自后端环境变量。
"""

from __future__ import annotations

import hmac

from fastapi import Header, Query

from app.config import settings
from app.core.errors import AppError


def _extract_token(authorization: str | None, token_query: str | None) -> str | None:
    if authorization:
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        return authorization.strip()
    return token_query


def require_access(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> None:
    """FastAPI 依赖：校验演示访问口令（可在配置中关闭）。"""
    if not settings.enable_access_control:
        return
    supplied = _extract_token(authorization, token)
    expected = settings.demo_access_token
    if not supplied or not hmac.compare_digest(str(supplied), str(expected)):
        raise AppError(
            "unauthorized",
            "访问口令无效或缺失，请提供演示访问口令。",
            status_code=401,
        )

"""华为云 MaaS 客户端（OpenAI 兼容，L2）。

关键约束：
- 只读 choices[0].message.content；绝不读取 reasoning_content（即使它非空）。
- 失败不抛裸异常，统一返回 reason 枚举：timeout / http_non_200 / json_parse / not_configured。
- API Key 只从配置读取，绝不硬编码、不写日志。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.config import settings


@dataclass
class MaaSResult:
    content: str | None
    usage: dict | None
    latency_ms: float
    reason: str | None = None
    finish_reason: str | None = None


class MaaSClient:
    def __init__(self) -> None:
        self.base_url = (settings.maas_base_url or "").rstrip("/")
        self.api_key = settings.maas_api_key
        self.model = settings.maas_model
        self.timeout = settings.maas_timeout
        self.max_tokens = settings.maas_max_tokens
        self.temperature = settings.maas_temperature

    def call(self, system_prompt: str, user_prompt: str) -> MaaSResult:
        start = time.perf_counter()
        if not self.api_key:
            return MaaSResult(None, None, 0.0, "not_configured")

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=self.timeout)
        except httpx.TimeoutException:
            return MaaSResult(None, None, (time.perf_counter() - start) * 1000, "timeout")
        except Exception:
            return MaaSResult(None, None, (time.perf_counter() - start) * 1000, "http_non_200")

        latency_ms = (time.perf_counter() - start) * 1000
        if resp.status_code != 200:
            return MaaSResult(None, None, latency_ms, "http_non_200")
        try:
            body = resp.json()
            choice = body["choices"][0]
            message = choice["message"]
        except Exception:
            return MaaSResult(None, None, latency_ms, "json_parse")

        # 严格只取 content；reasoning_content 一律忽略，绝不作为正文读取。
        content = message.get("content")
        usage = body.get("usage")
        finish_reason = choice.get("finish_reason")
        if (not content or not content.strip()) and finish_reason == "length":
            # 推理预算被 reasoning 耗尽导致 content 为空，重试无意义。
            return MaaSResult(content, usage, latency_ms, "truncated", finish_reason=finish_reason)
        return MaaSResult(content, usage, latency_ms, None, finish_reason=finish_reason)
"""配置回退单测：EXPLAINABILITY_BASE_URL 为空时继承 RETFOUND_BASE_URL。"""

from __future__ import annotations

from app.config import Settings


def test_explain_url_falls_back_to_retfound(monkeypatch):
    monkeypatch.delenv("EXPLAINABILITY_BASE_URL", raising=False)
    monkeypatch.setenv("RETFOUND_BASE_URL", "http://fallback.test")
    s = Settings(_env_file=None)
    assert s.explainability_base_url == "http://fallback.test"


def test_explain_url_none_when_both_unset(monkeypatch):
    monkeypatch.delenv("EXPLAINABILITY_BASE_URL", raising=False)
    monkeypatch.delenv("RETFOUND_BASE_URL", raising=False)
    s = Settings(_env_file=None)
    assert s.explainability_base_url is None


def test_explicit_explain_url_not_overridden(monkeypatch):
    monkeypatch.setenv("RETFOUND_BASE_URL", "http://retfound.test")
    monkeypatch.setenv("EXPLAINABILITY_BASE_URL", "http://explain.test")
    s = Settings(_env_file=None)
    assert s.explainability_base_url == "http://explain.test"
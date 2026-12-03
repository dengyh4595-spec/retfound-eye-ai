"""L2 LLM 报告链路测试：全部 monkeypatch 替换 MaaSClient，不打真实网络。"""

from __future__ import annotations

import json

import pytest

from app.config import settings
from app.schemas import Artifact, LabelPrediction, Prediction
from app.services.llm_client import MaaSResult
from app.services.llm_facts import build_facts
from app.services.llm_report import (
    generate_report,
    strip_fence,
    validate_evidence,
    validate_numbers,
    validate_wording,
)
from app.services.llm_schema import Finding, LLMReport
from app.services.retfound import CFP9_LABEL_ZH, CFP9_LABELS


@pytest.fixture(autouse=True)
def _test_key(monkeypatch):
    monkeypatch.setattr(settings, "maas_api_key", "test-key")


def _make_facts(raw_prob: float = 0.91):
    labels = [
        LabelPrediction(
            code=code,
            label=CFP9_LABEL_ZH[code],
            probability=raw_prob,
            raw_probability=raw_prob,
            calibrated_probability=raw_prob,
            threshold_probability=0.5,
            positive=(code == "dr"),
            exploratory=(code == "csc"),
        )
        for code in CFP9_LABELS
    ]
    pred = Prediction(
        class_code="dr",
        class_label="阳性",
        labels=labels,
        model_name="m",
        model_version="v",
        is_mock=False,
    )
    heatmap = Artifact(
        id="hm-1",
        type="heatmap",
        access_path="/api/v1/artifacts/hm-1",
        width=768,
        height=768,
        method="grad-cam",
        label="dr",
        cam_norm_std=0.2985,
        neighbor_corr=0.7181,
    )
    return build_facts("case-1", pred, labels, [heatmap], None, "m", "v")


def _valid_report_dict():
    return {
        "summary": (
            "本次为眼底多病种筛查结果，仅基于模型给出的结构化标签输出生成，属于筛查提示，"
            "不构成临床诊断，所有结果均需由专业医师结合临床情况进一步复核。"
        ),
        "quality_note": "本次未进行图像质量评估。",
        "findings": [
            {
                "label": "dr",
                "statement": "模型提示糖尿病视网膜病变相关改变，需人工复核。",
                "evidence_ids": ["label:dr"],
            }
        ],
        "negative_summary": "其余标签未检出本模型覆盖的病变。",
        "recommendations": [
            {"action": "建议人工复核", "reason_label": "dr", "urgency": "soon"}
        ],
        "report_source": "maas",
        "disclaimer": "本报告仅用于筛查辅助，不构成临床诊断。",
    }


def _valid_report() -> LLMReport:
    return LLMReport.model_validate(_valid_report_dict())


class _FakeClient:
    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    def call(self, system_prompt, user_prompt):
        index = min(self.calls, len(self._results) - 1)
        self.calls += 1
        return self._results[index]


def _patch_client(monkeypatch, results):
    fake = _FakeClient(results)
    monkeypatch.setattr("app.services.llm_report.MaaSClient", lambda: fake)
    return fake


def _result(content=None, reason=None):
    return MaaSResult(
        content=content,
        usage={"prompt_tokens": 1, "completion_tokens": 2},
        latency_ms=5.0,
        reason=reason,
    )


def _valid_json():
    return json.dumps(_valid_report_dict(), ensure_ascii=False)


# ---------------------------------------------------------------- 纯函数层
def test_strip_fence_extracts_json():
    raw = '这是结果：\n```json\n{"a": 1}\n```\n谢谢'
    assert strip_fence(raw) == '{"a": 1}'


def test_strip_fence_no_braces_returns_empty():
    assert strip_fence("没有花括号") == ""


def test_validate_numbers_rejects_unknown():
    report = _valid_report()
    report.summary = report.summary + "附加数值 0.66。"
    with pytest.raises(ValueError) as exc:
        validate_numbers(report, _make_facts())
    assert str(exc.value).startswith("fact_mismatch")


def test_validate_numbers_accepts_percent_and_decimal():
    report = _valid_report()
    report.summary = report.summary + "原始概率 0.91，折合百分比 91。"
    validate_numbers(report, _make_facts())


def test_validate_evidence_invalid_and_empty():
    facts = _make_facts()
    report = _valid_report()
    report.findings[0].evidence_ids = ["lesion:1"]
    with pytest.raises(ValueError, match="evidence_invalid"):
        validate_evidence(report, facts)
    report.findings[0].evidence_ids = []
    with pytest.raises(ValueError, match="evidence_invalid"):
        validate_evidence(report, facts)


def test_validate_wording_blocked_and_csc():
    report = _valid_report()
    report.summary = report.summary + "本报告可确诊该病。"
    with pytest.raises(ValueError, match="wording_blocked"):
        validate_wording(report)

    csc_report = _valid_report()
    csc_report.findings = [
        Finding(
            label="csc",
            statement="提示中心性浆液性脉络膜视网膜病变相关改变。",
            evidence_ids=["label:csc"],
        )
    ]
    with pytest.raises(ValueError, match="csc_missing_exploratory"):
        validate_wording(csc_report)


# ---------------------------------------------------------------- 编排层
def test_generate_success(monkeypatch):
    _patch_client(monkeypatch, [_result(content=_valid_json())])
    report, meta = generate_report(_make_facts())
    assert report.report_source == "maas"
    assert meta["attempts"] == 1


def test_two_timeouts_fallback(monkeypatch):
    _patch_client(monkeypatch, [_result(reason="timeout"), _result(reason="timeout")])
    report, meta = generate_report(_make_facts())
    assert report.report_source == "template"
    assert meta["attempts"] == 2
    assert meta["reasons"].count("timeout") == 2


def test_http_500_fallback(monkeypatch):
    _patch_client(monkeypatch, [_result(reason="http_non_200")])
    report, meta = generate_report(_make_facts())
    assert report.report_source == "template"
    assert "http_non_200" in meta["reasons"]


def test_non_json_content_fallback(monkeypatch):
    _patch_client(monkeypatch, [_result(content="这不是 JSON")])
    report, meta = generate_report(_make_facts())
    assert report.report_source == "template"
    assert "schema_invalid" in meta["reasons"]


def test_empty_content_ignores_reasoning(monkeypatch):
    # MaaSClient 只取 content；content 为空即便 reasoning_content 有值也不作为正文
    _patch_client(monkeypatch, [_result(content="")])
    report, meta = generate_report(_make_facts())
    assert report.report_source == "template"
    assert "json_parse" in meta["reasons"]


def test_retry_then_success(monkeypatch):
    _patch_client(
        monkeypatch,
        [_result(reason="timeout"), _result(content=_valid_json())],
    )
    report, meta = generate_report(_make_facts())
    assert report.report_source == "maas"
    assert meta["attempts"] == 2

class _FakeHttpResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def test_truncated_not_retried(monkeypatch):
    # 真实 MaaSClient + 假 HTTP：content 空且 finish_reason=length → truncated，只调 1 次
    calls = {"n": 0}

    def fake_post(*args, **kwargs):
        calls["n"] += 1
        body = {
            "choices": [
                {
                    "message": {"content": "", "reasoning_content": "极长的思考内容"},
                    "finish_reason": "length",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 0},
        }
        return _FakeHttpResponse(200, body)

    monkeypatch.setattr("app.services.llm_client.httpx.post", fake_post)
    report, meta = generate_report(_make_facts())
    assert report.report_source == "template"
    assert "truncated" in meta["reasons"]
    assert calls["n"] == 1

def test_template_reject_has_no_findings():
    from app.services.report_template import build_template_report

    facts = _make_facts()
    facts.image.quality_flag = "reject"
    report = build_template_report(facts)
    assert report.report_source == "template"
    assert report.findings == []
    assert any("重新采集" in r.action for r in report.recommendations)


def test_llm_reject_rule_in_prompt():
    from app.services.llm_report import SYSTEM_PROMPT

    assert "reject" in SYSTEM_PROMPT
    assert "findings 必须为空" in SYSTEM_PROMPT
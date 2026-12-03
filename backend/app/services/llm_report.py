"""LLM 报告生成编排（L2，依据 docs/llm-report-design.md §5/§6）。

流程：facts → prompts → MaaSClient.call → strip_fence → 结构校验 → 数字校验
      → 证据校验 → 措辞校验 → 成功返回；最多 2 次（主调用 + 重试 1 次）→ 模板兜底。

日志仅记录 reason / latency_ms / attempts / token 数；
禁止写 api_key、禁止写 facts 全文、禁止写 content 全文（最多前 120 字符）。
"""

from __future__ import annotations

import json
import logging
import re

from app.config import settings
from app.services.llm_client import MaaSClient, MaaSResult
from app.services.llm_schema import FactsPayload, LLMReport
from app.services.report_template import build_template_report

logger = logging.getLogger("tongzhi.llm_report")

_BLACKLIST = ["确诊", "诊断为", "建议手术", "建议用药", "处方", "治愈", "根治", "健康"]
_CSC_MARK = "（探索性结果，仅供参考）"
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")

SYSTEM_PROMPT = """【Capacity｜能力边界】
你是一个"眼底多病种筛查报告文字助手"，运行在 CFP-9 眼底筛查平台内。
只能基于下方 facts 中已给出的结构化所见进行表述，不得推断、补充或臆测 facts 之外的任何信息。
你没有看到任何图像，不得描述病灶位置、形态、颜色、边界。
禁止使用：确诊 / 诊断为 / 建议手术 / 建议用药 / 处方 / 治愈 / 根治 / 健康。
输出必须是单个 JSON 对象，不要 markdown 代码围栏，不要任何解释性文字。

【Role｜角色】
你不是医生，不做诊断，不出治疗意见。你的职责是把已经算好的机器筛查结果，
翻译为规范、克制、可复核的中文筛查报告，用于筛查归档与人工复核参考。

【Insight｜输入理解】
输入是一段 JSON facts：
- case_id / model：归档与来源标注；
- image：quality_flag、quality_score、resolution、crop.is_center_fallback；
- labels：固定 9 个标签，每个含 name、name_zh、raw_prob、threshold_prob、positive、exploratory；
- heatmaps：模型关注区域的统计量（cam_norm_std、neighbor_corr），不含图像。
判定口径：positive 已由模型给出，你只复述，绝不重新判定。

【Statement｜输出要求】
只输出一个 JSON 对象，字段如下：
- summary：字符串，60-200 字；
- quality_note：字符串；
- findings：数组，每项含 label、statement、evidence_ids（至少一项）；
- negative_summary：字符串；
- recommendations：数组，每项含 action、reason_label、urgency（routine / soon / urgent）；
- report_source：固定为 "maas"；
- disclaimer：字符串。
evidence_ids 只能取 "label:<name>" 或 "heatmap:<label>"，且必须存在于本次 facts。
数值必须与 facts 完全一致，不得换算、不得编造。

【Personality｜语言风格】
使用规范、克制的中文书面语；不夸大、不恐吓、不承诺；多用"提示/建议复核/建议随访"等中性措辞。

【Experiment｜硬性规则（违反即无效输出）】
A. csc 标签若进入 findings，其 statement 必须包含"（探索性结果，仅供参考）"，且不得作为核心结论。
B. normal 标签即使 positive=true，也只能表述为"未检出本模型覆盖的病变"，不得表述为眼部健康。
C. 若 image.quality_flag 为 "unknown"，quality_note 必须说明本次未进行图像质量评估，禁止编造质量结论。
D. 只做筛查建议（复核、转诊、随访、进一步检查），不得给治疗方案。
E. 正文中禁止出现模型名称、版本号、文件名、案例编号（case_id）及其中的任何数字或字母标识；
   需要指代时统一写「本模型」。
F. 正文中不得出现任何阿拉伯数字（包括数量、序号、日期）。数量一律用中文数字表述，
   例如写「三项」而不是「3 项」。唯一例外是 facts 中直接给出的概率与阈值数值，
   引用时必须原样照抄，不得四舍五入、不得换算成百分比。
G. 输出 JSON 后立即结束，不得追加任何解释、总结或客套话。
H. 若 image.quality_flag 为 "reject"，表示图像质量不合格：
   findings 必须为空数组，summary 与 quality_note 只能说明质量不合格与建议重新采集，
   禁止输出任何疾病相关所见或筛查结论。
"""

USER_TEMPLATE = """以下为本次筛查的结构化 facts（JSON，未经任何修饰，仅此为准）：

{facts_json}

请严格按 system 中的要求输出一个 JSON 对象。
输出字段清单：summary（60-200 字）、quality_note、findings（每项含 label、statement、evidence_ids）、
negative_summary、recommendations（每项含 action、reason_label、urgency）、report_source、disclaimer。
"""


def strip_fence(raw: str) -> str:
    """取第一个 "{" 到最后一个 "}" 的子串；找不到返回空串。"""
    if not raw:
        return ""
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return ""
    return raw[start : end + 1]


def validate_structure(content: str) -> LLMReport:
    """JSON 解析 + Pydantic 严格校验；任何异常统一抛 ValueError("schema_invalid")。"""
    try:
        data = json.loads(content)
        return LLMReport.model_validate(data)
    except Exception as exc:
        raise ValueError("schema_invalid") from exc


def _iter_text_fields(report: LLMReport):
    yield report.summary
    yield report.quality_note
    for finding in report.findings:
        yield finding.statement
    yield report.negative_summary
    for recommendation in report.recommendations:
        yield recommendation.action
    yield report.disclaimer


def _allowed_numbers(facts: FactsPayload) -> list[tuple[float, int]]:
    allowed: list[tuple[float, int]] = []
    for lb in facts.labels:
        allowed.append((round(lb.raw_prob, 2), 2))
        allowed.append((round(lb.raw_prob * 100, 1), 1))
        allowed.append((round(lb.threshold_prob, 2), 2))
    for hm in facts.heatmaps:
        allowed.append((round(hm.cam_norm_std, 3), 3))
        allowed.append((round(hm.neighbor_corr, 3), 3))
    return allowed


def validate_numbers(report: LLMReport, facts: FactsPayload) -> None:
    """正文每个阿拉伯数字都必须命中白名单，否则抛 ValueError("fact_mismatch:<n>")。"""
    allowed = _allowed_numbers(facts)
    for text in _iter_text_fields(report):
        for token in _NUMBER_RE.findall(text or ""):
            value = float(token)
            if not any(round(value, precision) == target for target, precision in allowed):
                raise ValueError(f"fact_mismatch:{token}")


def validate_evidence(report: LLMReport, facts: FactsPayload) -> None:
    """evidence_ids 必须是 label/heatmap 合法集的子集；finding 为空时通过。"""
    legal = {f"label:{lb.name}" for lb in facts.labels}
    legal |= {f"heatmap:{hm.label}" for hm in facts.heatmaps}
    for finding in report.findings:
        if not finding.evidence_ids:
            raise ValueError("evidence_invalid")
        if not set(finding.evidence_ids).issubset(legal):
            raise ValueError("evidence_invalid")


def validate_wording(report: LLMReport) -> None:
    """黑名单措辞命中即失败；csc 所见必须标注探索性。"""
    text = "\n".join(part or "" for part in _iter_text_fields(report))
    for word in _BLACKLIST:
        if word in text:
            raise ValueError(f"wording_blocked:{word}")
    for finding in report.findings:
        if finding.label == "csc" and _CSC_MARK not in finding.statement:
            raise ValueError("csc_missing_exploratory")


def generate_report(facts: FactsPayload) -> tuple[LLMReport, dict]:
    """最多调用 2 次（主 + 重试 1 次）；全失败回退模板报告。"""
    if not settings.llm_report_enabled:
        logger.warning("llm_report disabled by config")
        return build_template_report(facts), {
            "report_source": "template",
            "attempts": 0,
            "reasons": ["disabled"],
            "latency_ms": 0.0,
            "usage": None,
        }
    client = MaaSClient()
    user_prompt = USER_TEMPLATE.format(
        facts_json=json.dumps(facts.model_dump(), ensure_ascii=False)
    )

    attempts = 0
    total_latency = 0.0
    reasons: list[str] = []

    for attempt in (1, 2):
        attempts = attempt
        res: MaaSResult = client.call(SYSTEM_PROMPT, user_prompt)
        total_latency += res.latency_ms or 0.0

        if res.reason:
            reasons.append(res.reason)
            logger.warning(
                "llm_report attempt=%s reason=%s latency_ms=%.1f",
                attempt,
                res.reason,
                res.latency_ms,
            )
            if res.reason == "truncated":
                # 预算不足导致截断，重试只会再烧一次钱，直接跳出。
                break
            continue

        if not res.content or not res.content.strip():
            reasons.append("json_parse")
            logger.warning(
                "llm_report attempt=%s reason=json_parse latency_ms=%.1f",
                attempt,
                res.latency_ms,
            )
            continue

        content = strip_fence(res.content)
        try:
            report = validate_structure(content)
            validate_numbers(report, facts)
            validate_evidence(report, facts)
            validate_wording(report)
        except ValueError as exc:
            reason = str(exc)
            reasons.append(reason)
            logger.warning(
                "llm_report attempt=%s reason=%s latency_ms=%.1f content_preview=%r",
                attempt,
                reason,
                res.latency_ms,
                res.content[:120],
            )
            continue

        usage = res.usage or {}
        logger.info(
            "llm_report source=maas attempts=%s latency_ms=%.1f prompt_tokens=%s completion_tokens=%s",
            attempt,
            total_latency,
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
        return report, {
            "report_source": "maas",
            "attempts": attempt,
            "latency_ms": total_latency,
            "usage": res.usage,
            "reason": None,
        }

    report = build_template_report(facts)
    logger.warning(
        "llm_report source=template attempts=%s latency_ms=%.1f reasons=%s",
        attempts,
        total_latency,
        reasons,
    )
    return report, {
        "report_source": "template",
        "attempts": attempts,
        "reasons": reasons,
        "latency_ms": total_latency,
        "usage": None,
    }
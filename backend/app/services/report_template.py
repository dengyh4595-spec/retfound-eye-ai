"""模板兜底报告：MaaS 调用或校验失败时使用（文档 §4、§8）。

只复述 facts（阳性标签、阈值判定、探索性标注、免责声明），零推断。
report_source 恒为 "template"。
质量未接入：quality_note 固定"本次未进行图像质量评估"，不编造质量结论。
"""

from __future__ import annotations

from app.services.llm_schema import FactsPayload, Finding, LLMReport, Recommendation
from app.services.retfound import CFP9_LABEL_ZH

_DISCLAIMER = "本报告仅用于眼底筛查辅助，不构成临床诊断，所有结果须由专业医师结合临床复核。"
_QUALITY_NOTE = "本次未进行图像质量评估。"


def _label_zh(name: str) -> str:
    return CFP9_LABEL_ZH.get(name, name)


def build_template_report(facts: FactsPayload) -> LLMReport:
    if facts.image.quality_flag == "reject":
        return LLMReport(
            summary=(
                "本次图像质量标记为不合格，未进行疾病筛查判读。请重新采集符合要求的眼底图像后再行分析；"
                "在图像质量达标前，本次不输出任何筛查所见或结论，请以重新采集后的分析结果为准。"
            ),
            quality_note="本次图像质量标记为不合格（reject），不输出筛查所见。",
            findings=[],
            negative_summary="因图像质量不合格，本次不做阴性归纳。",
            recommendations=[
                Recommendation(
                    action="建议重新采集眼底图像后再次分析",
                    reason_label="quality",
                    urgency="soon",
                )
            ],
            report_source="template",
            disclaimer=_DISCLAIMER,
        )
    positives = [lb for lb in facts.labels if lb.positive]
    normal_positive = any(lb.name == "normal" and lb.positive for lb in facts.labels)

    findings: list[Finding] = []
    for lb in positives:
        if lb.name == "normal":
            statement = "未检出本模型覆盖的病变（正常眼底标签为阳性，仅表示本模型覆盖病种未提示阳性）。"
        elif lb.name == "csc":
            statement = "提示中心性浆液性脉络膜视网膜病变相关改变（探索性结果，仅供参考）。"
        else:
            statement = f"提示{_label_zh(lb.name)}相关改变，需人工复核。"
        findings.append(
            Finding(label=lb.name, statement=statement, evidence_ids=[f"label:{lb.name}"])
        )

    positive_names = "、".join(_label_zh(lb.name) for lb in positives if lb.name != "normal")
    if positive_names:
        summary = (
            "本次为眼底多病种筛查结果，仅基于九标签模型输出的结构化标签生成，属于筛查提示，"
            "不构成临床诊断。检出阳性标签："
            f"{positive_names}。其余标签未达阈值。所有结果均需由专业医师结合临床情况进一步复核。"
        )
    elif normal_positive:
        summary = (
            "本次为眼底多病种筛查结果，仅基于九标签模型输出的结构化标签生成，属于筛查提示，"
            "不构成临床诊断。本模型覆盖的病种均未检出提示性改变，但不代表眼部整体健康。"
            "所有结果均需由专业医师结合临床情况进一步复核。"
        )
    else:
        summary = (
            "本次为眼底多病种筛查结果，仅基于九标签模型输出的结构化标签生成，属于筛查提示，"
            "不构成临床诊断。本次未检出本模型覆盖病种的提示性改变。"
            "所有结果均需由专业医师结合临床情况进一步复核。"
        )

    negatives = [lb for lb in facts.labels if not lb.positive]
    if negatives:
        neg_names = "、".join(_label_zh(lb.name) for lb in negatives)
        negative_summary = f"未检出本模型覆盖的以下病变的提示性改变：{neg_names}。"
    else:
        negative_summary = "本次全部标签均为阳性，未检出阴性标签。"

    recommendations: list[Recommendation] = []
    for lb in positives:
        if lb.name == "normal":
            continue
        recommendations.append(
            Recommendation(
                action="建议人工复核并结合临床进一步检查",
                reason_label=lb.name,
                urgency="routine" if lb.exploratory else "soon",
            )
        )
    if not recommendations:
        recommendations.append(
            Recommendation(action="建议定期随访", reason_label="normal", urgency="routine")
        )

    return LLMReport(
        summary=summary,
        quality_note=_QUALITY_NOTE,
        findings=findings,
        negative_summary=negative_summary,
        recommendations=recommendations,
        report_source="template",
        disclaimer=_DISCLAIMER,
    )
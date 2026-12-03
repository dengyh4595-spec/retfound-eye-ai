"""facts 组装：把已算好的结构化结果整理成 LLM 唯一可见的输入（文档 §3）。

硬约束：
- labels 严格按固定 9 标签顺序输出，name_zh 用固定映射表，不交给 LLM。
- csc 的 exploratory 恒为 true。
- heatmaps 只放 label / cam_norm_std / neighbor_corr，禁止任何图像信息。
- 禁止放入 raw_logit、任何患者信息。
质量模块未接入（backend/app/services/quality.py 恒 not_integrated）：
- quality_flag 一律填 "unknown"，quality_score 填 None，禁止编造质量结论。
"""

from __future__ import annotations

import logging

from app.schemas import Artifact, LabelPrediction, Prediction, QualityResult
from app.services.llm_schema import (
    CropFact,
    FactsPayload,
    HeatmapFact,
    ImageFact,
    LabelFact,
    ModelFact,
)
from app.services.retfound import CFP9_LABEL_ZH, CFP9_LABELS

logger = logging.getLogger("tongzhi.llm_facts")


def _raw_prob(item: LabelPrediction) -> float:
    if item.raw_probability is not None:
        return float(item.raw_probability)
    if item.probability is not None:
        return float(item.probability)
    raise ValueError(f"标签 {item.code} 缺少概率，拒绝编造 facts 概率")


def build_facts(
    task_id: str,
    prediction: Prediction,
    labels: list[LabelPrediction],
    heatmaps: list[Artifact],
    quality_result: QualityResult | None,
    model_name: str,
    model_version: str,
) -> FactsPayload:
    # quality_result 本轮不参与：质量模块恒 not_integrated，按修正①统一填 unknown/null。
    _ = quality_result

    by_code = {item.code: item for item in labels}
    label_facts: list[LabelFact] = []
    for code in CFP9_LABELS:
        item = by_code.get(code)
        if item is None:
            raise ValueError(f"缺少标签 {code}，facts 必须覆盖固定 9 标签")
        threshold = item.threshold_probability
        if threshold is None:
            raise ValueError(f"标签 {code} 缺少阈值概率，拒绝编造")
        label_facts.append(
            LabelFact(
                name=code,
                name_zh=CFP9_LABEL_ZH.get(code, item.label or code),
                raw_prob=_raw_prob(item),
                threshold_prob=float(threshold),
                positive=bool(item.positive),
                exploratory=True if code == "csc" else bool(item.exploratory),
            )
        )

    heatmap_facts: list[HeatmapFact] = []
    for hm in heatmaps or []:
        label = getattr(hm, "label", None)
        cam = getattr(hm, "cam_norm_std", None)
        neighbor = getattr(hm, "neighbor_corr", None)
        if not label:
            continue
        if cam is None or neighbor is None:
            logger.warning("heatmap_stats_missing label=%s", label)
            continue
        heatmap_facts.append(
            HeatmapFact(
                label=str(label),
                cam_norm_std=float(cam),
                neighbor_corr=float(neighbor),
            )
        )

    image = ImageFact(
        quality_flag="unknown",
        quality_score=None,
        resolution="unknown",
        crop=CropFact(is_center_fallback=False),
    )
    return FactsPayload(
        case_id=task_id,
        model=ModelFact(name=model_name or "unknown", version=model_version or "unknown"),
        image=image,
        labels=label_facts,
        heatmaps=heatmap_facts,
    )
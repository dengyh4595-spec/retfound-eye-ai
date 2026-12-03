"""LLM 报告链路的 Pydantic 契约（L2，依据 docs/llm-report-design.md §3/§4）。

全部模型 `extra="forbid"`，禁止 LLM 夹带未定义字段。
facts 只接收白名单字段：不含 raw_logit、图像、患者信息。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

QualityFlag = Literal["ok", "reject", "unknown"]


class ModelFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str


class CropFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_center_fallback: bool = False


class ImageFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quality_flag: QualityFlag
    quality_score: float | None = None
    resolution: str
    crop: CropFact = Field(default_factory=CropFact)


class LabelFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    name_zh: str
    raw_prob: float = Field(..., ge=0.0, le=1.0)
    threshold_prob: float = Field(..., ge=0.0, le=1.0)
    positive: bool
    exploratory: bool


class HeatmapFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    cam_norm_std: float = Field(..., ge=0.0)
    neighbor_corr: float = Field(..., ge=-1.0, le=1.0)


class FactsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    model: ModelFact
    image: ImageFact
    labels: list[LabelFact] = Field(..., min_length=9, max_length=9)
    heatmaps: list[HeatmapFact] = Field(default_factory=list)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    statement: str = Field(..., min_length=4, max_length=200)
    evidence_ids: list[str] = Field(..., min_length=1)


class Recommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., min_length=2, max_length=60)
    reason_label: str
    urgency: Literal["routine", "soon", "urgent"]


class LLMReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=60, max_length=200)
    quality_note: str = Field(..., min_length=2, max_length=200)
    findings: list[Finding] = Field(default_factory=list)
    negative_summary: str = Field(..., min_length=2, max_length=300)
    recommendations: list[Recommendation] = Field(default_factory=list)
    report_source: Literal["maas", "template"]
    disclaimer: str = Field(..., min_length=4, max_length=300)
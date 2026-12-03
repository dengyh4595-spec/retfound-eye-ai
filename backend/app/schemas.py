"""Pydantic v2 数据模型：API 请求/响应与统一接口契约。

这些模型同时作为可校验的接口契约，前后端据此保持一致。
缺失数据一律使用 null，不用 0 假装测量结果。
"""

from __future__ import annotations

import datetime as dt
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------- 枚举
class EyeSide(str, Enum):
    left = "left"
    right = "right"
    unknown = "unknown"


class TaskStatus(str, Enum):
    queued = "queued"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class RunMode(str, Enum):
    mock = "mock"
    real = "real"


class ModuleState(str, Enum):
    ok = "ok"
    mock = "mock"
    not_integrated = "not_integrated"
    failed = "failed"
    missing = "missing"


EvidenceType = Literal[
    "model_output",
    "image_evidence",
    "measurement",
    "knowledge",
    "source",
    "report_statement",
]


# ---------------------------------------------------------------- 结构化结果
class Source(BaseModel):
    id: str
    title: str
    url: str | None = None
    version_or_date: str | None = None
    is_mock: bool = True


class Artifact(BaseModel):
    """图像附件：通过受控接口访问，携带尺寸与对齐/变换信息。

    热力图可携带所属标签与置信信息；`transform` 内可放 crop bbox
    （orig_w/orig_h/x0/y0/x1/y1，原图坐标），供前端按区域叠加。
    """

    id: str
    type: Literal["original", "heatmap", "segmentation"]
    access_path: str  # 相对 API 访问路径，绝不含服务器文件系统路径
    width: int
    height: int
    align: str = "same_canvas_as_original"
    transform: dict[str, float | int | bool] = Field(default_factory=dict)
    method: str
    is_mock: bool = True
    note: str | None = None
    # 热力图标签元信息（默认 None，保证旧数据反序列化不炸）
    label: str | None = None
    label_zh: str | None = None
    probability: float | None = None
    calibrated_probability: float | None = None
    threshold_probability: float | None = None
    exploratory: bool = False
    method_detail: str | None = None
    # 热力图质量统计量（来自 /v1/explain 的 heatmaps[].meta；取不到为 None，禁止造数）
    cam_norm_std: float | None = None
    neighbor_corr: float | None = None


class Evidence(BaseModel):
    id: str
    type: EvidenceType
    title: str
    description: str
    source_id: str | None = None
    artifact_id: str | None = None
    is_mock: bool = True


class KnowledgeNode(BaseModel):
    id: str
    type: EvidenceType
    label: str
    description: str = ""
    is_mock: bool = True


class KnowledgeEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str
    source_id: str | None = None
    evidence_id: str | None = None
    is_mock: bool = True


class ReportSection(BaseModel):
    id: str
    title: str
    content: str
    evidence_ids: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    id: str
    title: str
    description: str
    evidence_ids: list[str] = Field(default_factory=list)
    is_mock: bool = True


class LabelPrediction(BaseModel):
    """单个标签的独立 sigmoid 输出与阈值判定。"""

    code: str
    label: str
    raw_logit: float | None = None
    probability: float | None = None
    raw_probability: float | None = None
    calibrated_probability: float | None = None
    threshold_logit: float | None = None
    threshold_probability: float | None = None
    positive: bool = False
    exploratory: bool = False


class Prediction(BaseModel):
    class_code: str
    class_label: str
    score: float | None = None
    score_meaning: str = "模型输出分数，未经校准，不等同于患病概率"
    class_scores: dict[str, float | None] = Field(default_factory=dict)
    task_type: Literal["single_label", "multi_label"] = "single_label"
    labels: list[LabelPrediction] = Field(default_factory=list)
    positive_labels: list[str] = Field(default_factory=list)
    model_name: str | None = None
    model_version: str | None = None
    decision_rule: str | None = None
    is_mock: bool = True


class StructuralMetrics(BaseModel):
    available: bool = False
    cup_disc_ratio: float | None = None
    rim_area_ratio: float | None = None
    is_mock: bool = True
    note: str | None = None


class QualityResult(BaseModel):
    status: ModuleState
    message: str
    metrics: dict | None = None
    is_mock: bool = True


class ModuleStatus(BaseModel):
    name: str
    status: ModuleState
    message: str = ""
    reason: str | None = None


class AnalysisResult(BaseModel):
    task_id: str
    mode: RunMode
    model_name: str
    model_version: str
    prediction: Prediction
    quality_result: QualityResult | None = None
    structural_metrics: StructuralMetrics | None = None
    findings: list[Finding] = Field(default_factory=list)
    image_artifacts: list[Artifact] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    knowledge_nodes: list[KnowledgeNode] = Field(default_factory=list)
    knowledge_edges: list[KnowledgeEdge] = Field(default_factory=list)
    report_sections: list[ReportSection] = Field(default_factory=list)
    llm_report: dict | None = None
    llm_meta: dict | None = None
    limitations: list[str] = Field(default_factory=list)
    module_statuses: list[ModuleStatus] = Field(default_factory=list)
    is_mock: bool = True
    generated_at: dt.datetime


# ---------------------------------------------------------------- 任务 / 图片
class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    image_id: str
    eye_side: EyeSide
    status: TaskStatus
    current_step: str
    mode: RunMode
    created_at: dt.datetime
    updated_at: dt.datetime
    completed_at: dt.datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    is_example: bool = False
    thumbnail_path: str | None = None


class ImageOut(BaseModel):
    id: str
    original_filename: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    eye_side: EyeSide
    created_at: dt.datetime
    access_path: str
    thumbnail_path: str


class CreateAnalysisIn(BaseModel):
    image_id: str
    eye_side: EyeSide | None = None


class TaskListOut(BaseModel):
    items: list[TaskOut]
    total: int
    page: int
    page_size: int


class HealthOut(BaseModel):
    status: str
    app: str
    run_mode: RunMode
    worker_enabled: bool
    time: dt.datetime


# ---------------------------------------------------------------- 统一错误
class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody

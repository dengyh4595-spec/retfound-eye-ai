// 与后端 Pydantic 契约保持一致的前端类型定义。

export type EyeSide = "left" | "right" | "unknown";
export type TaskStatus = "queued" | "processing" | "completed" | "failed";
export type RunMode = "mock" | "real";
export type ModuleState = "ok" | "mock" | "not_integrated" | "failed" | "missing";
export type EvidenceType =
  | "model_output"
  | "image_evidence"
  | "measurement"
  | "knowledge"
  | "source"
  | "report_statement";

export interface Task {
  id: string;
  image_id: string;
  eye_side: EyeSide;
  status: TaskStatus;
  current_step: string;
  mode: RunMode;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  error_code: string | null;
  error_message: string | null;
  is_example: boolean;
  thumbnail_path: string | null;
}

export interface ImageOut {
  id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  width: number;
  height: number;
  eye_side: EyeSide;
  created_at: string;
  access_path: string;
  thumbnail_path: string;
}

export interface Artifact {
  id: string;
  type: "original" | "heatmap" | "segmentation";
  access_path: string;
  width: number;
  height: number;
  align: string;
  // 可携带 crop bbox（orig_w/orig_h/x0/y0/x1/y1，原图坐标）
  transform: Record<string, number | boolean>;
  method: string;
  is_mock: boolean;
  note: string | null;
  // 热力图标签元信息
  label: string | null;
  label_zh: string | null;
  probability: number | null;
  calibrated_probability: number | null;
  threshold_probability: number | null;
  exploratory: boolean;
  method_detail: string | null;
}

export interface Source {
  id: string;
  title: string;
  url: string | null;
  version_or_date: string | null;
  is_mock: boolean;
}

export interface Evidence {
  id: string;
  type: EvidenceType;
  title: string;
  description: string;
  source_id: string | null;
  artifact_id: string | null;
  is_mock: boolean;
}

export interface KnowledgeNode {
  id: string;
  type: EvidenceType;
  label: string;
  description: string;
  is_mock: boolean;
}

export interface KnowledgeEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  source_id: string | null;
  evidence_id: string | null;
  is_mock: boolean;
}

export interface ReportSection {
  id: string;
  title: string;
  content: string;
  evidence_ids: string[];
}

export interface Finding {
  id: string;
  title: string;
  description: string;
  evidence_ids: string[];
  is_mock: boolean;
}

export interface LabelPrediction {
  code: string;
  label: string;
  raw_logit: number | null;
  probability: number | null;
  raw_probability: number | null;
  calibrated_probability: number | null;
  threshold_logit: number | null;
  threshold_probability: number | null;
  positive: boolean;
  exploratory: boolean;
}

export interface Prediction {
  class_code: string;
  class_label: string;
  score: number | null;
  score_meaning: string;
  class_scores: Record<string, number | null>;
  task_type: "single_label" | "multi_label";
  labels: LabelPrediction[];
  positive_labels: string[];
  model_name: string | null;
  model_version: string | null;
  decision_rule: string | null;
  is_mock: boolean;
}

export interface StructuralMetrics {
  available: boolean;
  cup_disc_ratio: number | null;
  rim_area_ratio: number | null;
  is_mock: boolean;
  note: string | null;
}

export interface QualityResult {
  status: ModuleState;
  message: string;
  metrics: Record<string, unknown> | null;
  is_mock: boolean;
}

export interface ModuleStatus {
  name: string;
  status: ModuleState;
  message: string;
  reason: string | null;
}

// LLM 报告模块（L2 后端契约）。llm_report 为 null 时（mock 模式）前端保持旧渲染逻辑。
export interface LlmFinding {
  label: string;
  statement: string;
  evidence_ids: string[];
}

export interface LlmRecommendation {
  action: string;
  reason_label: string;
  urgency: "routine" | "soon" | "urgent";
}

export interface LlmReport {
  summary: string;
  quality_note: string;
  findings: LlmFinding[];
  negative_summary: string;
  recommendations: LlmRecommendation[];
  report_source: "maas" | "template";
  disclaimer: string;
}

export interface LlmMeta {
  report_source: "maas" | "template";
  attempts: number;
  latency_ms: number;
  usage: Record<string, unknown> | null;
  reason?: string | null;
  reasons?: string[] | null;
}

export interface AnalysisResult {
  task_id: string;
  mode: RunMode;
  model_name: string;
  model_version: string;
  prediction: Prediction;
  quality_result: QualityResult | null;
  structural_metrics: StructuralMetrics | null;
  findings: Finding[];
  image_artifacts: Artifact[];
  evidence: Evidence[];
  sources: Source[];
  knowledge_nodes: KnowledgeNode[];
  knowledge_edges: KnowledgeEdge[];
  report_sections: ReportSection[];
  llm_report?: LlmReport | null;
  llm_meta?: LlmMeta | null;
  limitations: string[];
  module_statuses: ModuleStatus[];
  is_mock: boolean;
  generated_at: string;
}

export interface TaskListOut {
  items: Task[];
  total: number;
  page: number;
  page_size: number;
}

export interface HealthOut {
  status: string;
  app: string;
  run_mode: RunMode;
  worker_enabled: boolean;
  time: string;
}

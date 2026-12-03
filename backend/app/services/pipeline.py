"""分析流程编排（Pipeline）。

上传图片 → 质量检查 → 分类模型 → 图像解释 → 知识检索 → 报告生成 → 保存结构化结果。
- 分类模型失败：整个任务失败，绝不假装成功。
- 分类模型是必需模块：失败即中止整任务，绝不假装成功。
- 解释/知识/报告是可选模块：未配置或运行失败时标记 missing/failed，并返回部分结果。
- 可选模块缺失时绝不回退为 mock 内容。
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.core.errors import AppError
from app.models import utcnow
from app.schemas import (
    AnalysisResult,
    Artifact,
    Evidence,
    KnowledgeEdge,
    KnowledgeNode,
    ModuleState,
    ModuleStatus,
    Prediction,
    StructuralMetrics,
)
from app.services.explainability import ExplainabilityService
from app.services.knowledge import KnowledgeBundle, KnowledgeService
from app.services.quality import ImageQualityService
from app.services.report import ReportOutput, ReportService
from app.services.retfound import RetFoundService
from app.services.storage import get_storage

logger = logging.getLogger("tongzhi.pipeline")


class AnalysisPipeline:
    def __init__(self) -> None:
        self.quality = ImageQualityService()
        self.retfound = RetFoundService()
        self.explain = ExplainabilityService()
        self.knowledge = KnowledgeService()
        self.report = ReportService()

    # ------------------------------------------------------------------
    def _step(self, db: Session, task: models.Task, step: str) -> None:
        task.current_step = step
        task.updated_at = utcnow()
        db.commit()

    # ------------------------------------------------------------------
    def run(self, db: Session, task: models.Task) -> None:
        storage = get_storage()
        image = db.get(models.Image, task.image_id)
        if image is None:
            raise AppError("image_missing", "任务关联的图片不存在。", 404)
        image_path = storage.path("images", image.stored_filename)
        size = (image.width, image.height)
        mode = task.mode

        # 1) 图像质量检查（未接入，仅返回状态）
        self._step(db, task, "图像质量检查")
        quality = self.quality.analyze(image_path)

        # 2) 图像解释（可选，优先）：real 模式直接用 /v1/explain 返回的 labels 作为预测，
        #    happy path 只调用一次模型服务；失败/未配置时不伪造任何图像产物。
        explain_artifacts: list[Artifact] = []
        structural_metrics = None
        prediction: Prediction | None = None
        if settings.explain_enabled:
            self._step(db, task, "生成图像解释与证据")
            try:
                explain_artifacts, structural_metrics, explain_status, prediction = self.explain.explain(
                    image_path, size, task.id, storage
                )
            except AppError as exc:
                if exc.code == "service_not_configured":
                    explain_status = ModuleStatus(
                        name="explainability",
                        status=ModuleState.missing,
                        message="图像解释服务未配置；不生成热力图、分割图或结构指标。",
                    )
                else:
                    explain_status = ModuleStatus(
                        name="explainability", status=ModuleState.failed, message=exc.message
                    )
        else:
            explain_status = ModuleStatus(
                name="explainability",
                status=ModuleState.missing,
                message="图像解释已关闭；不生成热力图或分割图。",
                reason="explain_disabled",
            )

        # 3) 分类模型（必需，失败即中止整任务）：优先使用解释服务返回的 labels
        self._step(db, task, "调用分类模型")
        if prediction is None:
            prediction = self.retfound.predict(image_path, task.eye_side)

        # real 模式下结构测量尚未接入：即便 explain 失败/未配置，也返回对象 + available=false，
        # 与 mock 模式形态一致，前端据此显示“未接入”，不显示 0 或占位数值。
        if structural_metrics is None and mode == "real":
            structural_metrics = StructuralMetrics(
                available=False,
                cup_disc_ratio=None,
                rim_area_ratio=None,
                is_mock=False,
                note="结构测量模块尚未接入，未生成杯盘比等测量值。",
            )

        module_statuses: list[ModuleStatus] = [
            ModuleStatus(
                name="retfound",
                status=ModuleState.mock if mode == "mock" else ModuleState.ok,
                message=(
                    "分类结果为固定模拟输出，仅用于流程演示。"
                    if mode == "mock"
                    else "CFP-9 真实分类服务已接入；输出 9 个独立 sigmoid 概率。"
                ),
            ),
            ModuleStatus(name="quality", status=quality.status, message=quality.message),
            explain_status,
        ]

        # 4) 知识检索（可选）
        self._step(db, task, "检索知识图谱")
        try:
            kb: KnowledgeBundle = self.knowledge.retrieve(task.id, prediction.class_label)
        except AppError as exc:
            kb = KnowledgeBundle()
            if exc.code == "service_not_configured":
                kb.module_status = ModuleStatus(
                    name="knowledge",
                    status=ModuleState.missing,
                    message="知识检索服务未配置；不生成知识节点或来源资料。",
                )
            else:
                kb.module_status = ModuleStatus(
                    name="knowledge", status=ModuleState.failed, message=exc.message
                )
        module_statuses.append(kb.module_status)

        # 5) 组装基础证据与图像附件
        original_artifact = Artifact(
            id=f"{task.id}-original",
            type="original",
            access_path=f"{settings.api_prefix}/images/{image.id}/file",
            width=image.width,
            height=image.height,
            align="same_canvas_as_original",
            transform={"scale_x": 1.0, "scale_y": 1.0, "rotate_deg": 0.0, "translate_x": 0.0, "translate_y": 0.0},
            method="原始上传图像（已做方向校正与 EXIF 清理）",
            is_mock=task.is_example,  # 示例报告的原图为合成素材
            note="示例合成图像，非真实患者照片。" if task.is_example else None,
        )
        artifacts: list[Artifact] = [original_artifact, *explain_artifacts]

        evidence: list[Evidence] = []
        evidence.append(
            Evidence(
                id=f"{task.id}-ev-model",
                type="model_output",
                title="模型输出（分类）",
                description=(
                    f"摘要：{prediction.class_label}；阳性标签：{', '.join(prediction.positive_labels) or '无'}；"
                    f"9 标签独立概率见模型结果。分数说明：{prediction.score_meaning}"
                ),
                is_mock=prediction.is_mock,
            )
        )
        evidence.append(
            Evidence(
                id=f"{task.id}-ev-img",
                type="image_evidence",
                title="上传眼底彩照",
                description="本次分析所使用的原始图像（已方向校正）。",
                artifact_id=original_artifact.id,
                is_mock=task.is_example,
            )
        )
        for art in explain_artifacts:
            if art.type == "heatmap":
                ev_id = f"{task.id}-ev-heatmap-{art.label}" if art.label else f"{task.id}-ev-heatmap"
                ev_title = f"模型关注区域（{art.label_zh}）" if art.label_zh else "模型关注区域（热力图）"
            else:
                ev_id = f"{task.id}-ev-{art.type}"
                ev_title = "分割轮廓"
            evidence.append(
                Evidence(
                    id=ev_id,
                    type="image_evidence",
                    title=ev_title,
                    description=art.note or art.method,
                    artifact_id=art.id,
                    is_mock=art.is_mock,
                )
            )
        evidence.extend(kb.evidence)

        # 6) 报告生成（可选）
        self._step(db, task, "生成报告")
        try:
            report_out: ReportOutput = self.report.generate(
                task.id,
                prediction,
                task.eye_side,
                artifacts,
                structural_metrics,
                quality,
                kb,
                list(evidence),
            )
        except AppError as exc:
            if exc.code == "service_not_configured":
                reason = "报告生成服务未配置；已回退为仅复述模型输出的本地规则摘要。"
            else:
                reason = f"报告生成模块运行失败；已回退为本地规则摘要：{exc.message}"
            report_out = self.report.fallback_generate(
                task.id, prediction, task.eye_side, list(evidence), reason
            )
        module_statuses.append(report_out.module_status)
        evidence.extend(report_out.evidence)

        # 7) 知识链路节点/边：接入模型输出节点与报告描述节点
        knowledge_nodes: list[KnowledgeNode] = list(kb.knowledge_nodes)
        knowledge_edges: list[KnowledgeEdge] = list(kb.knowledge_edges)
        model_node_id = f"{task.id}-kn-model"
        knowledge_nodes.append(
            KnowledgeNode(
                id=model_node_id,
                type="model_output",
                label=f"模型输出：{prediction.class_label}",
                description="图像分析结果/模型输出节点。",
                is_mock=prediction.is_mock,
            )
        )
        if kb.primary_concept_id:
            knowledge_edges.append(
                KnowledgeEdge(
                    id=f"{task.id}-ke-model",
                    source=model_node_id,
                    target=kb.primary_concept_id,
                    label="预测后证据关联（报告解释用，非模型内部推理）",
                    evidence_id=f"{task.id}-ev-model",
                    is_mock=prediction.is_mock,
                )
            )
        model_evidence_artifact = next((a for a in explain_artifacts if a.type == "heatmap"), None)
        if model_evidence_artifact and kb.primary_concept_id:
            heat_ev_id = (
                f"{task.id}-ev-heatmap-{model_evidence_artifact.label}"
                if model_evidence_artifact.label
                else f"{task.id}-ev-heatmap"
            )
            knowledge_nodes.append(
                KnowledgeNode(
                    id=f"{task.id}-kn-heat",
                    type="image_evidence",
                    label="模型关注区域（热力图）",
                    description="图像证据节点。",
                    is_mock=model_evidence_artifact.is_mock,
                )
            )
            knowledge_edges.append(
                KnowledgeEdge(
                    id=f"{task.id}-ke-heat",
                    source=f"{task.id}-kn-heat",
                    target=model_node_id,
                    label="图像证据",
                    evidence_id=heat_ev_id,
                    is_mock=model_evidence_artifact.is_mock,
                )
            )
        # 报告描述节点（每个 report_statement 证据）
        for ev in report_out.evidence:
            if ev.type == "report_statement":
                knowledge_nodes.append(
                    KnowledgeNode(
                        id=ev.id,
                        type="report_statement",
                        label=ev.title,
                        description=ev.description,
                        is_mock=ev.is_mock,
                    )
                )
                if kb.primary_concept_id:
                    knowledge_edges.append(
                        KnowledgeEdge(
                            id=f"{task.id}-ke-{ev.id}",
                            source=kb.primary_concept_id,
                            target=ev.id,
                            label="用于报告描述",
                            evidence_id=ev.id,
                            is_mock=ev.is_mock,
                        )
                    )

        # 8) 校验证据引用均存在
        all_ids = {e.id for e in evidence}
        referenced: set[str] = set()
        for f in report_out.findings:
            referenced.update(f.evidence_ids)
        for s in report_out.report_sections:
            referenced.update(s.evidence_ids)
        missing = referenced - all_ids
        if missing:
            raise AppError(
                "evidence_reference_error",
                f"报告引用了不存在的证据编号：{', '.join(sorted(missing))}",
                500,
            )

        # 9) 组装并保存结构化结果
        result = AnalysisResult(
            task_id=task.id,
            mode=mode,  # type: ignore[arg-type]
            model_name=prediction.model_name or settings.model_name,
            model_version=prediction.model_version or settings.model_version,
            prediction=prediction,
            quality_result=quality,
            structural_metrics=structural_metrics,
            findings=report_out.findings,
            image_artifacts=artifacts,
            evidence=evidence,
            sources=kb.sources,
            knowledge_nodes=knowledge_nodes,
            knowledge_edges=knowledge_edges,
            report_sections=report_out.report_sections,
            llm_report=report_out.llm_report.model_dump() if report_out.llm_report else None,
            llm_meta=report_out.llm_meta,
            limitations=report_out.limitations,
            module_statuses=module_statuses,
            is_mock=(mode == "mock"),
            generated_at=utcnow(),
        )

        payload = result.model_dump(mode="json")
        row = db.get(models.AnalysisResultRow, task.id)
        if row is None:
            row = models.AnalysisResultRow(task_id=task.id, payload=payload)
            db.add(row)
        else:
            row.payload = payload
            row.updated_at = utcnow()

        task.status = "completed"
        task.current_step = "分析完成"
        task.completed_at = utcnow()
        task.updated_at = utcnow()
        task.error_code = None
        task.error_message = None
        db.commit()


pipeline = AnalysisPipeline()

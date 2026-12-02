"""报告生成服务适配器。

原则（mock 与 real 均遵守）：
- 只依据传入的 findings 与 evidence 组织文本，不新增病征、测量值或文献来源。
- 每条报告段落通过 evidence_ids 关联已存在的证据；引用不存在的证据会被过滤/报错。
- 不改动原始分类分数与测量值。
- 模拟模式下，全部文本带"模拟"性质并标注 is_mock。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import settings
from app.core.errors import AppError
from app.schemas import (
    Artifact,
    Evidence,
    Finding,
    ModuleState,
    ModuleStatus,
    Prediction,
    QualityResult,
    ReportSection,
    StructuralMetrics,
)
from app.services.knowledge import KnowledgeBundle


@dataclass
class ReportOutput:
    findings: list[Finding] = field(default_factory=list)
    report_sections: list[ReportSection] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    module_status: ModuleStatus = field(
        default_factory=lambda: ModuleStatus(name="report", status=ModuleState.missing)
    )


class ReportService:
    def generate(
        self,
        task_id: str,
        prediction: Prediction,
        eye_side: str,
        artifacts: list[Artifact],
        structural_metrics: StructuralMetrics | None,
        quality_result: QualityResult | None,
        knowledge: KnowledgeBundle,
        available_evidence: list[Evidence],
    ) -> ReportOutput:
        if settings.run_mode == "mock":
            return self._mock_generate(
                task_id, prediction, eye_side, artifacts, structural_metrics, knowledge, available_evidence
            )
        return self._real_generate(
            task_id, prediction, eye_side, artifacts, structural_metrics, knowledge, available_evidence
        )

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _artifact_id(artifacts: list[Artifact], kind: str) -> str | None:
        for a in artifacts:
            if a.type == kind:
                return a.id
        return None

    # ------------------------------------------------------------ mock
    def _mock_generate(
        self,
        task_id: str,
        prediction: Prediction,
        eye_side: str,
        artifacts: list[Artifact],
        structural_metrics: StructuralMetrics | None,
        knowledge: KnowledgeBundle,
        available_evidence: list[Evidence],
    ) -> ReportOutput:
        available_ids = {e.id for e in available_evidence}
        heatmap_id = self._artifact_id(artifacts, "heatmap")
        seg_id = self._artifact_id(artifacts, "segmentation")

        # 报告陈述类证据（新增，纳入可用集合）
        rep_1 = Evidence(
            id=f"{task_id}-ev-rep-1",
            type="report_statement",
            title="报告描述：存在提示性影像改变（模拟）",
            description="基于模型分数与模型关注区域（模拟）生成的描述性文字，非临床诊断结论。",
            is_mock=True,
        )
        rep_2 = Evidence(
            id=f"{task_id}-ev-rep-2",
            type="report_statement",
            title="报告描述：建议人工复核",
            description="本报告为模拟结果，须由专业医师结合临床与其它检查人工复核。",
            is_mock=True,
        )
        new_evidence = [rep_1, rep_2]

        # 报告陈述证据将在本服务内新增，引用它们也是合法的
        allowed_ids = available_ids | {rep_1.id, rep_2.id}

        def keep(ids: list[str]) -> list[str]:
            return [i for i in ids if i in allowed_ids]

        # 结构化发现
        findings = [
            Finding(
                id=f"{task_id}-find-1",
                title="模型关注区域（模拟）" if heatmap_id else "模型关注区域（未生成）",
                description=(
                    "模型输出提示关注区域（模拟热力图叠加于原图），仅用于界面演示，不代表已确认病灶。"
                    if heatmap_id
                    else "本次未生成热力图（模拟图像产物默认关闭），不以占位图替代，避免误导。"
                ),
                evidence_ids=keep([f"{task_id}-ev-heatmap"]) if heatmap_id else [],
                is_mock=True,
            ),
            Finding(
                id=f"{task_id}-find-2",
                title="结构测量（未接入）",
                description="结构测量模块尚未接入，未生成杯盘比(CDR)等定量指标，报告中不提供任何测量数值。",
                evidence_ids=[],
                is_mock=True,
            ),
        ]

        artifact_note = (
            "热力图/分割图为界面演示用的规则合成结果，不代表模型真实关注区域。"
            if (heatmap_id or seg_id)
            else "本次未生成热力图/分割图（模拟图像产物已关闭），不展示任何占位图。"
        )
        limitations = [
            "本报告为模拟分析（mock），非真实 RETFound 模型结果，不能用于临床诊断。",
            artifact_note,
            "结构测量模块尚未接入，未提供杯盘比等定量指标（相关字段为 null）。",
            "知识概念与来源均为示例数据，非真实文献或医学结论。",
            "图片像素内可能含可识别文字，EXIF 清理不等于完整脱敏。",
        ]

        sections = [
            ReportSection(
                id=f"{task_id}-sec-1",
                title="分析摘要",
                content=(
                    f"本次为模拟分析（非真实模型结果）。模型类别的输出为「{prediction.class_label}」，"
                    f"模型分数约 {prediction.score}（未经校准，不等同于患病概率）。眼别："
                    f"{ {'left': '左眼', 'right': '右眼', 'unknown': '未知'}.get(eye_side, '未知') }。"
                ),
                evidence_ids=keep([f"{task_id}-ev-model", rep_1.id]),
            ),
            ReportSection(
                id=f"{task_id}-sec-2",
                title="证据说明",
                content=(
                    (
                        "图像证据：上传的眼底彩照及模型关注区域叠加图。"
                        if (heatmap_id or seg_id)
                        else "图像证据：仅上传的眼底彩照；本次未生成热力图/分割图。"
                    )
                    + "知识证据：与青光眼影像学相关的示例知识概念（仅用于报告解释，不代表模型内部推理过程）。"
                    "所有证据编号可点击查看对应来源。"
                ),
                evidence_ids=keep(
                    [f"{task_id}-ev-img", f"{task_id}-ev-heatmap"]
                    + ([f"{task_id}-ev-k1", f"{task_id}-ev-src1"] if knowledge.primary_concept_id else [])
                    + [rep_1.id]
                ),
            ),
            ReportSection(
                id=f"{task_id}-sec-3",
                title="局限性与人工复核",
                content="；".join(limitations),
                evidence_ids=keep([rep_2.id]),
            ),
        ]

        return ReportOutput(
            findings=findings,
            report_sections=sections,
            limitations=limitations,
            evidence=new_evidence,
            module_status=ModuleStatus(
                name="report",
                status=ModuleState.mock,
                message="报告由模板化规则生成（模拟），仅依据已提供的证据编号。",
            ),
        )

    # ------------------------------------------------------------ real
    def _real_generate(
        self,
        task_id: str,
        prediction: Prediction,
        eye_side: str,
        artifacts: list[Artifact],
        structural_metrics: StructuralMetrics | None,
        knowledge: KnowledgeBundle,
        available_evidence: list[Evidence],
    ) -> ReportOutput:
        if not settings.report_base_url:
            raise AppError(
                "service_not_configured",
                "RUN_MODE=real 但未配置 REPORT_BASE_URL，无法生成报告，已中止。",
                status_code=503,
            )
        import httpx

        available_ids = {e.id for e in available_evidence}
        payload = {
            "task_id": task_id,
            "prediction": {
                "class_code": prediction.class_code,
                "class_label": prediction.class_label,
                "score": prediction.score,
                "score_meaning": prediction.score_meaning,
            },
            "eye_side": eye_side,
            # 只允许模型读取下列已存在证据；不得新增病征、测量值或文献
            "evidence": [
                {
                    "id": e.id,
                    "type": e.type,
                    "title": e.title,
                    "description": e.description,
                    "source_id": e.source_id,
                }
                for e in available_evidence
            ],
            "instructions": (
                "仅依据上述 prediction 与 evidence 组织报告文本；"
                "不得新增病征、测量值或文献来源；不得修改 prediction 的分数；"
                "返回 JSON：{sections:[{id,title,content,evidence_ids}], limitations:[str]}，"
                "其中 evidence_ids 只能取自给定 evidence.id。"
            ),
        }
        url = settings.report_base_url.rstrip("/") + "/v1/report"
        headers = {}
        if settings.report_api_key:
            headers["Authorization"] = f"Bearer {settings.report_api_key}"
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=settings.real_service_timeout)
            resp.raise_for_status()
            body = resp.json()
        except httpx.TimeoutException as exc:
            raise AppError("report_service_timeout", "报告生成服务超时。", 504) from exc
        except Exception as exc:
            raise AppError(
                "report_service_failed", f"报告生成服务调用失败：{type(exc).__name__}", 502
            ) from exc

        raw_sections = body.get("sections") or []
        if not isinstance(raw_sections, list):
            raise AppError("report_service_invalid", "报告服务返回结构不符合约定协议。", 502)

        sections: list[ReportSection] = []
        for s in raw_sections:
            try:
                ev_ids = [e for e in s.get("evidence_ids", []) if e in available_ids]
                if len(ev_ids) != len(s.get("evidence_ids", [])):
                    # 引用了不存在的证据 → 视为服务返回不合规
                    raise AppError(
                        "report_service_invalid",
                        "报告服务引用了不存在的 evidence_id，已拒绝该报告。",
                        502,
                    )
                sections.append(
                    ReportSection(
                        id=str(s["id"]),
                        title=str(s["title"]),
                        content=str(s["content"]),
                        evidence_ids=ev_ids,
                    )
                )
            except (KeyError, TypeError) as exc:
                raise AppError("report_service_invalid", "报告服务返回段落字段缺失。", 502) from exc

        limitations = [str(x) for x in body.get("limitations", [])]
        return ReportOutput(
            findings=[],
            report_sections=sections,
            limitations=limitations,
            evidence=[],
            module_status=ModuleStatus(name="report", status=ModuleState.ok, message="真实报告服务已接入。"),
        )

    # ------------------------------------------------------------ fallback
    def fallback_generate(
        self,
        task_id: str,
        prediction: Prediction,
        eye_side: str,
        available_evidence: list[Evidence],
        reason: str,
    ) -> ReportOutput:
        """在可选报告服务缺失时，生成仅依据模型输出的本地规则摘要。"""
        available_ids = {e.id for e in available_evidence}
        statement = Evidence(
            id=f"{task_id}-ev-report-local",
            type="report_statement",
            title="本地规则摘要：依据 CFP-9 模型输出生成",
            description=(
                "报告生成服务未接入；本段为平台本地规则摘要，只复述模型标签与概率，"
                "不新增病征、测量值或文献来源，不代表大语言模型报告。"
            ),
            is_mock=False,
        )
        allowed_ids = available_ids | {statement.id}

        def keep(ids: list[str]) -> list[str]:
            return [i for i in ids if i in allowed_ids]

        eye_label = {"left": "左眼", "right": "右眼", "unknown": "未知"}.get(eye_side, "未知")
        label_lines = []
        for item in prediction.labels:
            p = item.calibrated_probability
            p_text = "—" if p is None else f"{p:.3f}"
            state = "阳性" if item.positive else "未达阈值"
            extra = "（exploratory）" if item.exploratory else ""
            label_lines.append(f"{item.label}{extra}: {p_text} / {state}")
        label_text = "；".join(label_lines) if label_lines else "模型未返回逐标签结果"

        positives = [x for x in prediction.labels if x.positive]
        finding_ids = keep([f"{task_id}-ev-model", statement.id])
        findings = [
            Finding(
                id=f"{task_id}-find-cfp9",
                title=f"CFP-9 模型输出：{prediction.class_label}",
                description=(
                    f"阳性标签 {len(positives)} 个"
                    + ("：" + "、".join(x.label for x in positives) if positives else "。")
                    + "。多标签概率彼此独立，不表示临床确诊或多病共存诊断。"
                ),
                evidence_ids=finding_ids,
                is_mock=False,
            )
        ]
        sections = [
            ReportSection(
                id=f"{task_id}-sec-cfp9-summary",
                title="分析摘要",
                content=(
                    f"眼别：{eye_label}。模型摘要：{prediction.class_label}。"
                    f"逐标签校准概率与阈值判定：{label_text}。"
                    f"决策规则：{prediction.decision_rule or 'raw_logit > threshold_logit'}。"
                ),
                evidence_ids=keep([f"{task_id}-ev-model", statement.id]),
            ),
            ReportSection(
                id=f"{task_id}-sec-cfp9-limit",
                title="局限性",
                content=(
                    "本结果为研究用途辅助筛查输出，不构成诊断。阈值与温度校准仅来自验证集；"
                    "csc 为 exploratory；IDRID train/val 已参与训练，官方 test 103 张不是"
                    "严格 unseen-dataset external validation。所有阳性标签均须由专业医师复核。"
                ),
                evidence_ids=keep([statement.id]),
            ),
        ]
        limitations = [
            reason,
            "本地规则摘要只复述模型输出，不包含真实热力图、分割、杯盘比或外部知识来源。",
            "模型为研究用途，不构成临床诊断。",
        ]
        return ReportOutput(
            findings=findings,
            report_sections=sections,
            limitations=limitations,
            evidence=[statement],
            module_status=ModuleStatus(
                name="report",
                status=ModuleState.missing,
                message=reason,
            ),
        )


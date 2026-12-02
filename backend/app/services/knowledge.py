"""知识检索服务适配器。

返回知识概念节点、来源文献、概念-来源关系，以及对应的知识/来源证据。
演示知识节点与文献均标注为示例（is_mock=True），不编造真实论文、DOI 或医学出处。

注意：本服务的知识仅用于"预测后的报告解释/证据关联"，不代表 RETFound 内部推理过程。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import settings
from app.core.errors import AppError
from app.schemas import (
    Evidence,
    KnowledgeEdge,
    KnowledgeNode,
    ModuleState,
    ModuleStatus,
    Source,
)


@dataclass
class KnowledgeBundle:
    sources: list[Source] = field(default_factory=list)
    knowledge_nodes: list[KnowledgeNode] = field(default_factory=list)
    knowledge_edges: list[KnowledgeEdge] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    primary_concept_id: str | None = None
    module_status: ModuleStatus = field(
        default_factory=lambda: ModuleStatus(name="knowledge", status=ModuleState.missing)
    )


class KnowledgeService:
    def retrieve(self, task_id: str, prediction_label: str) -> KnowledgeBundle:
        if settings.run_mode == "mock":
            return self._mock_retrieve(task_id)
        return self._real_retrieve(task_id, prediction_label)

    # ------------------------------------------------------------ mock
    def _mock_retrieve(self, task_id: str) -> KnowledgeBundle:
        source_id = f"{task_id}-source-1"
        concept_1 = f"{task_id}-kn-1"
        concept_2 = f"{task_id}-kn-2"
        source_node = f"{task_id}-kn-src-1"

        source = Source(
            id=source_id,
            title="示例知识条目：青光眼影像学基础（非真实文献，无 DOI）",
            url=None,
            version_or_date="示例版 2026",
            is_mock=True,
        )
        nodes = [
            KnowledgeNode(
                id=concept_1,
                type="knowledge",
                label="青光眼相关的视神经结构改变（示例概念）",
                description="示例知识概念，仅用于演示图像证据到报告描述的关联链，非真实医学结论。",
                is_mock=True,
            ),
            KnowledgeNode(
                id=concept_2,
                type="knowledge",
                label="杯盘比(CDR)增大常被临床关注（示例概念）",
                description="示例知识概念（演示用）。本平台第一版不对其进行任何测量。",
                is_mock=True,
            ),
            KnowledgeNode(
                id=source_node,
                type="source",
                label=source.title,
                description="示例来源占位，非真实文献。",
                is_mock=True,
            ),
        ]
        edges = [
            KnowledgeEdge(
                id=f"{task_id}-ke-1",
                source=concept_2,
                target=concept_1,
                label="相关概念",
                is_mock=True,
            ),
            KnowledgeEdge(
                id=f"{task_id}-ke-2",
                source=concept_1,
                target=source_node,
                label="来源",
                source_id=source_id,
                is_mock=True,
            ),
        ]
        evidence = [
            Evidence(
                id=f"{task_id}-ev-k1",
                type="knowledge",
                title="知识概念：视神经结构改变（示例）",
                description="示例知识概念，作为报告解释的证据关联，非真实医学出处。",
                source_id=source_id,
                is_mock=True,
            ),
            Evidence(
                id=f"{task_id}-ev-src1",
                type="source",
                title=source.title,
                description="示例来源条目，无真实 URL / DOI。",
                source_id=source_id,
                is_mock=True,
            ),
        ]
        return KnowledgeBundle(
            sources=[source],
            knowledge_nodes=nodes,
            knowledge_edges=edges,
            evidence=evidence,
            primary_concept_id=concept_1,
            module_status=ModuleStatus(
                name="knowledge",
                status=ModuleState.mock,
                message="知识节点与来源均为示例数据，仅用于演示证据链。",
            ),
        )

    # ------------------------------------------------------------ real
    def _real_retrieve(self, task_id: str, prediction_label: str) -> KnowledgeBundle:
        if not settings.knowledge_base_url:
            raise AppError(
                "service_not_configured",
                "RUN_MODE=real 但未配置 KNOWLEDGE_BASE_URL，无法检索知识图谱，已中止。",
                status_code=503,
            )
        import httpx

        url = settings.knowledge_base_url.rstrip("/") + "/v1/retrieve"
        headers = {}
        if settings.knowledge_api_key:
            headers["Authorization"] = f"Bearer {settings.knowledge_api_key}"
        try:
            resp = httpx.post(
                url,
                json={"prediction_label": prediction_label, "limit": 10},
                headers=headers,
                timeout=settings.real_service_timeout,
            )
            resp.raise_for_status()
            body = resp.json()
        except httpx.TimeoutException as exc:
            raise AppError("knowledge_service_timeout", "知识检索服务超时。", 504) from exc
        except Exception as exc:
            raise AppError(
                "knowledge_service_failed",
                f"知识检索服务调用失败：{type(exc).__name__}",
                status_code=502,
            ) from exc

        try:
            sources = [Source(is_mock=False, **s) for s in body.get("sources", [])]
            knowledge_nodes = [KnowledgeNode(is_mock=False, **n) for n in body.get("nodes", [])]
            knowledge_edges = [KnowledgeEdge(is_mock=False, **e) for e in body.get("edges", [])]
        except (TypeError, ValueError) as exc:
            raise AppError("knowledge_service_invalid", "知识检索服务返回结构不符合约定协议。", 502) from exc

        evidence: list[Evidence] = []
        for n in knowledge_nodes:
            if n.type == "knowledge":
                evidence.append(
                    Evidence(
                        id=f"{task_id}-ev-{n.id}",
                        type="knowledge",
                        title=n.label,
                        description=n.description,
                        is_mock=False,
                    )
                )
        primary = next((n.id for n in knowledge_nodes if n.type == "knowledge"), None)
        return KnowledgeBundle(
            sources=sources,
            knowledge_nodes=knowledge_nodes,
            knowledge_edges=knowledge_edges,
            evidence=evidence,
            primary_concept_id=primary,
            module_status=ModuleStatus(name="knowledge", status=ModuleState.ok, message="真实知识检索服务已接入。"),
        )

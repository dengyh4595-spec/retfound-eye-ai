import { useMemo, useState } from "react";
import ReactECharts from "echarts-for-react";
import type { EChartsOption } from "echarts";
import type { KnowledgeEdge, KnowledgeNode } from "../types";

const TYPE_META: Record<string, { label: string; color: string }> = {
  model_output: { label: "模型输出", color: "#2a7fb8" },
  image_evidence: { label: "图像证据", color: "#0e7c7b" },
  measurement: { label: "测量结果", color: "#6b7c85" },
  knowledge: { label: "知识节点", color: "#7b61c9" },
  source: { label: "来源资料", color: "#b7791f" },
  report_statement: { label: "报告描述", color: "#137a4b" },
};

interface Props {
  nodes: KnowledgeNode[];
  edges: KnowledgeEdge[];
}

export function KnowledgeChain({ nodes, edges }: Props) {
  const [view, setView] = useState<"graph" | "list">("graph");
  const [selected, setSelected] = useState<KnowledgeNode | null>(null);

  const nodeMap = useMemo(() => {
    const m = new Map<string, KnowledgeNode>();
    nodes.forEach((n) => m.set(n.id, n));
    return m;
  }, [nodes]);

  const categories = useMemo(() => {
    const types = Array.from(new Set(nodes.map((n) => n.type)));
    return types.map((t) => ({ name: TYPE_META[t]?.label || t }));
  }, [nodes]);

  const option: EChartsOption = useMemo(() => {
    const catIndex = (type: string) => categories.findIndex((c) => c.name === (TYPE_META[type]?.label || type));
    const validEdges = edges.filter((e) => nodeMap.has(e.source) && nodeMap.has(e.target));
    return {
      tooltip: {
        formatter: (params: unknown) => {
          const p = params as { dataType?: string; data?: { name?: string; description?: string } };
          if (p.dataType === "node") {
            return `<b>${p.data?.name ?? ""}</b><br/>${p.data?.description ?? ""}`;
          }
          return "";
        },
      },
      legend: [{ data: categories.map((c) => c.name), bottom: 0, textStyle: { fontSize: 12 } }],
      series: [
        {
          type: "graph",
          layout: "force",
          roam: true,
          draggable: true,
          categories,
          label: { show: true, fontSize: 11, color: "#1e2b31" },
          force: { repulsion: 260, edgeLength: [90, 170], gravity: 0.08 },
          edgeSymbol: ["none", "arrow"],
          edgeSymbolSize: 7,
          lineStyle: { color: "#cfd8dd", width: 1.4, curveness: 0.06 },
          emphasis: { focus: "adjacency", lineStyle: { width: 2.4 } },
          data: nodes.map((n) => ({
            id: n.id,
            name: n.label,
            description: n.description,
            category: catIndex(n.type),
            symbolSize: n.type === "knowledge" ? 56 : n.type === "source" ? 44 : 40,
            itemStyle: { color: TYPE_META[n.type]?.color || "#8aa0a8" },
          })),
          links: validEdges.map((e) => ({
            source: e.source,
            target: e.target,
            label: { show: true, fontSize: 10, color: "#71828b", formatter: e.label },
          })),
        },
      ],
    };
  }, [nodes, edges, categories, nodeMap]);

  const onEvents = {
    click: (params: unknown) => {
      const p = params as { dataType?: string; data?: { id?: string } };
      if (p.dataType === "node" && p.data?.id && nodeMap.has(p.data.id)) {
        setSelected(nodeMap.get(p.data.id) || null);
      }
    },
  };

  return (
    <div>
      <div className="row-between" style={{ marginBottom: 12 }}>
        <div className="hint">
          证据链：图像分析结果/模型输出 → 相关知识概念 → 来源资料 → 报告描述。知识仅用于预测后的报告解释，不代表 RETFound 内部推理过程。
        </div>
        <div className="tabs no-print">
          <button className={view === "graph" ? "active" : ""} onClick={() => setView("graph")}>
            图形视图
          </button>
          <button className={view === "list" ? "active" : ""} onClick={() => setView("list")}>
            列表视图
          </button>
        </div>
      </div>

      {view === "graph" ? (
        <div className="kg-wrap">
          <div className="kg-canvas">
            <ReactECharts option={option} style={{ height: "100%", width: "100%" }} onEvents={onEvents} notMerge />
          </div>
          <div className="kg-side">
            {selected ? (
              <div>
                <div className="row" style={{ marginBottom: 8 }}>
                  <span
                    className="dot-type"
                    style={{
                      width: 9,
                      height: 9,
                      borderRadius: "50%",
                      background: TYPE_META[selected.type]?.color,
                      display: "inline-block",
                    }}
                  />
                  <span className="badge badge-muted">{TYPE_META[selected.type]?.label || selected.type}</span>
                </div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>{selected.label}</div>
                <div className="muted" style={{ fontSize: 13 }}>
                  {selected.description || "暂无描述"}
                </div>
                {selected.is_mock && (
                  <div className="badge badge-mock" style={{ marginTop: 10 }}>
                    示例节点
                  </div>
                )}
              </div>
            ) : (
              <div className="muted" style={{ fontSize: 13 }}>
                点击左侧节点查看详情。不同颜色代表不同类型：模型输出、图像证据、知识节点、来源资料、报告描述等。
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="kg-list-view">
          <div className="kg-list-col">
            <h4>节点（{nodes.length}）</h4>
            {nodes.map((n) => (
              <div key={n.id} className="kg-node-item" onClick={() => setSelected(n)}>
                <div className="lbl">
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: "50%",
                      background: TYPE_META[n.type]?.color || "#8aa0a8",
                      display: "inline-block",
                    }}
                  />
                  {n.label}
                  <span className="badge badge-muted" style={{ marginLeft: "auto", fontSize: 11 }}>
                    {TYPE_META[n.type]?.label || n.type}
                  </span>
                </div>
                <div className="desc">{n.description}</div>
              </div>
            ))}
          </div>
          <div className="kg-list-col">
            <h4>关系（{edges.length}）</h4>
            {edges.map((e) => {
              const s = nodeMap.get(e.source);
              const t = nodeMap.get(e.target);
              return (
                <div key={e.id} className="edge-item">
                  <span>{s?.label || e.source}</span>
                  <span className="rel"> — {e.label} → </span>
                  <span>{t?.label || e.target}</span>
                  {e.source_id && <span className="badge badge-mock" style={{ marginLeft: 6 }}>来源</span>}
                  {e.evidence_id && <span className="badge badge-info" style={{ marginLeft: 6 }}>证据引用</span>}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

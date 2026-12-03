import type { LlmMeta } from "../types";

interface Props {
  source: "maas" | "template";
  meta?: LlmMeta | null;
}

function title(source: "maas" | "template", meta?: LlmMeta | null): string {
  const attempts = meta?.attempts != null ? `${meta.attempts} 次` : "—";
  const latency = meta?.latency_ms != null ? `${meta.latency_ms} ms` : "—";
  const way = source === "maas" ? "华为云 MaaS" : "模板兜底";
  return `生成方式：${way} · 尝试 ${attempts} · 延迟 ${latency}`;
}

export function ReportSourceBadge({ source, meta }: Props) {
  if (source === "maas") {
    return (
      <span className="badge badge-success" title={title(source, meta)}>
        AI 摘要 · 华为云 MaaS
      </span>
    );
  }
  return (
    <span className="badge badge-warn" title={title(source, meta)}>
      模板生成 · AI 服务不可用
    </span>
  );
}
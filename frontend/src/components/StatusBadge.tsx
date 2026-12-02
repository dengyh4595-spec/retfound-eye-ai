import type { TaskStatus, RunMode } from "../types";

const STATUS_LABEL: Record<TaskStatus, string> = {
  queued: "排队中",
  processing: "处理中",
  completed: "已完成",
  failed: "已失败",
};

const STATUS_CLASS: Record<TaskStatus, string> = {
  queued: "badge badge-muted",
  processing: "badge badge-info",
  completed: "badge badge-success",
  failed: "badge badge-danger",
};

export function StatusBadge({ status }: { status: TaskStatus }) {
  return <span className={STATUS_CLASS[status]}>{STATUS_LABEL[status]}</span>;
}

export function ModeBadge({ mode }: { mode: RunMode }) {
  if (mode === "mock") {
    return <span className="badge badge-mock">模拟模式</span>;
  }
  return <span className="badge badge-info">真实模式</span>;
}

export function ModuleStateBadge({ state }: { state: string }) {
  const map: Record<string, { cls: string; label: string }> = {
    ok: { cls: "badge badge-success", label: "正常" },
    mock: { cls: "badge badge-mock", label: "模拟" },
    not_integrated: { cls: "badge badge-warn", label: "尚未接入" },
    failed: { cls: "badge badge-danger", label: "失败" },
    missing: { cls: "badge badge-muted", label: "缺失" },
  };
  const item = map[state] || { cls: "badge badge-muted", label: state };
  return <span className={item.cls}>{item.label}</span>;
}

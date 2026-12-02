import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, assetUrl, ApiError } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { ModeBadge, StatusBadge } from "../components/StatusBadge";
import type { Task, TaskListOut, TaskStatus } from "../types";

const PAGE_SIZE = 10;

function fmt(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}

export function HistoryPage() {
  const navigate = useNavigate();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<TaskStatus | "">("");
  const [data, setData] = useState<TaskListOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Task | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.listAnalyses(page, PAGE_SIZE, statusFilter);
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "加载历史任务失败。");
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  async function onRetry(t: Task) {
    setBusy(true);
    setError("");
    try {
      await api.retry(t.id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "重试失败。");
    } finally {
      setBusy(false);
    }
  }

  async function onDelete() {
    if (!deleteTarget) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteAnalysis(deleteTarget.id);
      setDeleteTarget(null);
      // 若当前页删空则回退一页
      if (data && data.items.length === 1 && page > 1) {
        setPage((p) => p - 1);
      } else {
        await load();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "删除失败。");
    } finally {
      setBusy(false);
    }
  }

  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div>
      <div className="page-head">
        <h1>历史任务</h1>
        <p>查看已保存的分析任务，支持按状态筛选、打开详情、重试失败任务与删除任务。刷新页面后数据仍保留。</p>
      </div>

      <div className="card">
        <div className="card-body">
          <div className="filter-bar no-print">
            <div className="field" style={{ margin: 0, minWidth: 180 }}>
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as TaskStatus | "");
                  setPage(1);
                }}
              >
                <option value="">全部状态</option>
                <option value="queued">排队中</option>
                <option value="processing">处理中</option>
                <option value="completed">已完成</option>
                <option value="failed">已失败</option>
              </select>
            </div>
            <button className="btn btn-sm" onClick={() => void load()} disabled={loading}>
              刷新
            </button>
            <div className="topbar-spacer" />
            <span className="hint">共 {total} 条</span>
          </div>

          {error && <div className="alert alert-error">{error}</div>}

          {loading ? (
            <div className="center-block">
              <span className="spinner" />
              加载中…
            </div>
          ) : !data || data.items.length === 0 ? (
            <div className="empty">
              暂无历史任务。
              <div style={{ marginTop: 12 }}>
                <button className="btn btn-primary" onClick={() => navigate("/")}>
                  去上传分析
                </button>
              </div>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>图片</th>
                    <th>任务编号</th>
                    <th>创建时间</th>
                    <th>状态</th>
                    <th>运行模式</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((t) => (
                    <tr key={t.id}>
                      <td>
                        {t.thumbnail_path ? (
                          <img className="thumb-img" src={assetUrl(t.thumbnail_path)} alt="缩略图" />
                        ) : (
                          <div className="thumb-img" />
                        )}
                      </td>
                      <td>
                        <span className="mono">{t.id.slice(0, 8)}…</span>
                        <div className="hint">{t.current_step}</div>
                      </td>
                      <td className="hint">{fmt(t.created_at)}</td>
                      <td>
                        <StatusBadge status={t.status} />
                        {t.error_message && <div className="hint" style={{ maxWidth: 200 }}>{t.error_message}</div>}
                      </td>
                      <td>
                        <ModeBadge mode={t.mode} />
                      </td>
                      <td>
                        <div className="row-actions no-print">
                          <button className="btn btn-sm" onClick={() => navigate(`/reports/${t.id}`)}>
                            详情
                          </button>
                          {(t.status === "failed" || t.status === "completed") && (
                            <button className="btn btn-sm" onClick={() => void onRetry(t)} disabled={busy}>
                              重试
                            </button>
                          )}
                          <button className="btn btn-sm btn-danger" onClick={() => setDeleteTarget(t)} disabled={busy}>
                            删除
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="pagination no-print">
            <button className="btn btn-sm" disabled={page <= 1 || loading} onClick={() => setPage((p) => p - 1)}>
              上一页
            </button>
            <span className="hint">
              第 {page} / {totalPages} 页
            </span>
            <button
              className="btn btn-sm"
              disabled={page >= totalPages || loading}
              onClick={() => setPage((p) => p + 1)}
            >
              下一页
            </button>
          </div>
        </div>
      </div>

      <ConfirmModal
        open={!!deleteTarget}
        title="确认删除任务"
        message={`将删除任务 ${deleteTarget ? deleteTarget.id.slice(0, 8) : ""}… 及其分析结果与相关图片文件，该操作不可撤销。`}
        confirmText="删除"
        danger
        busy={busy}
        onConfirm={() => void onDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

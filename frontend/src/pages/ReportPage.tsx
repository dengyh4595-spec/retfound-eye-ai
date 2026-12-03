import { useCallback, useEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { DisclaimerBlock } from "../components/DisclaimerBlock";
import { FindingsList } from "../components/FindingsList";
import { ImageViewer } from "../components/ImageViewer";
import { KnowledgeChain } from "../components/KnowledgeChain";
import { ModeBadge, ModuleStateBadge, StatusBadge } from "../components/StatusBadge";
import { ReportSourceBadge } from "../components/ReportSourceBadge";
import type { AnalysisResult, Artifact, Evidence, Task } from "../types";

const EVIDENCE_META: Record<string, { label: string; color: string }> = {
  model_output: { label: "模型输出", color: "#2a7fb8" },
  image_evidence: { label: "图像证据", color: "#0e7c7b" },
  measurement: { label: "测量结果", color: "#6b7c85" },
  knowledge: { label: "知识节点", color: "#7b61c9" },
  source: { label: "来源资料", color: "#b7791f" },
  report_statement: { label: "报告描述", color: "#137a4b" },
};

function fmt(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}

function findArtifact(arts: Artifact[], type: Artifact["type"]): Artifact | undefined {
  return arts.find((a) => a.type === type);
}

export function ReportPage() {
  const { taskId = "" } = useParams();
  const navigate = useNavigate();
  const [task, setTask] = useState<Task | null>(null);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedEvidence, setSelectedEvidence] = useState<string>("");
  const [retrying, setRetrying] = useState(false);
  const [jumpLabelCode, setJumpLabelCode] = useState("");
  const cancelled = useRef(false);
  const evidenceRef = useRef<HTMLDivElement | null>(null);
  const imageViewerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    cancelled.current = false;
    return () => {
      cancelled.current = true;
    };
  }, []);

  const loadResult = useCallback(
    async (id: string) => {
      try {
        const res = await api.getResult(id);
        if (cancelled.current) return;
        setResult(res);
        setError("");
      } catch (err) {
        if (cancelled.current) return;
        setError(err instanceof ApiError ? err.message : "加载报告结果失败。");
      } finally {
        if (!cancelled.current) setLoading(false);
      }
    },
    [],
  );

  const pollUntilDone = useCallback(
    async (id: string) => {
      for (let i = 0; i < 240; i++) {
        if (cancelled.current) return;
        await new Promise((r) => setTimeout(r, 1200));
        try {
          const t = await api.getAnalysis(id);
          if (cancelled.current) return;
          setTask(t);
          if (t.status === "completed") {
            await loadResult(id);
            return;
          }
          if (t.status === "failed") {
            setError(t.error_message || "分析失败，请重试。");
            setLoading(false);
            return;
          }
        } catch (err) {
          if (cancelled.current) return;
          setError(err instanceof ApiError ? err.message : "查询任务失败。");
          setLoading(false);
          return;
        }
      }
      setError("分析耗时过长，请稍后在历史任务中查看。");
      setLoading(false);
    },
    [loadResult],
  );

  const bootstrap = useCallback(
    async (id: string) => {
      setLoading(true);
      setError("");
      setResult(null);
      try {
        const t = await api.getAnalysis(id);
        if (cancelled.current) return;
        setTask(t);
        if (t.status === "completed") {
          await loadResult(id);
        } else if (t.status === "failed") {
          setError(t.error_message || "任务已失败，可点击重试。");
          setLoading(false);
        } else {
          void pollUntilDone(id);
        }
      } catch (err) {
        if (cancelled.current) return;
        setError(err instanceof ApiError ? err.message : "加载任务失败。");
        setLoading(false);
      }
    },
    [loadResult, pollUntilDone],
  );

  useEffect(() => {
    if (taskId) void bootstrap(taskId);
  }, [taskId, bootstrap]);

  async function retry() {
    if (!taskId) return;
    setRetrying(true);
    setError("");
    try {
      await api.retry(taskId);
      await bootstrap(taskId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "重试失败。");
    } finally {
      setRetrying(false);
    }
  }

  function selectEvidence(id: string) {
    setSelectedEvidence(id);
    setTimeout(() => evidenceRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
  }

  if (loading) {
    return (
      <div className="center-block" style={{ minHeight: 320 }}>
        <span className="spinner" />
        <div>正在加载报告… {task ? task.current_step : ""}</div>
      </div>
    );
  }

  if (error && !result) {
    return (
      <div>
        <div className="page-head">
          <h1>报告详情</h1>
        </div>
        <div className="card card-pad">
          <div className="alert alert-error">{error}</div>
          <div className="row">
            <button className="btn btn-primary" onClick={retry} disabled={retrying}>
              {retrying ? "重试中…" : "重试分析"}
            </button>
            <Link className="btn" to="/history">
              返回历史任务
            </Link>
            <Link className="btn btn-ghost" to="/">
              返回上传
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!task || !result) return null;

  const original = findArtifact(result.image_artifacts, "original");
  const heatmaps = result.image_artifacts.filter((a) => a.type === "heatmap");
  const segmentation = findArtifact(result.image_artifacts, "segmentation");
  const structural = result.structural_metrics;
  const structuralUnavailable = !structural || structural.available === false;
  const evidenceMap = new Map(result.evidence.map((e) => [e.id, e]));
  const selected: Evidence | undefined = evidenceMap.get(selectedEvidence);
  const sourceOf = (id: string | null) => (id ? result.sources.find((s) => s.id === id) : undefined);

  const llmReport = result.llm_report ?? null;
  const labelMap = new Map(
    result.prediction.labels.map((l) => [l.code, { zh: l.label, exploratory: l.exploratory }]),
  );
  const heatmapLabels = heatmaps.map((h) => h.label).filter((x): x is string => !!x);

  function jumpToLabel(code: string) {
    setJumpLabelCode(code);
    window.requestAnimationFrame(() => {
      document
        .getElementById(`label-row-${code}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }

  function jumpToHeatmap(label: string) {
    const viewer = imageViewerRef.current;
    if (!viewer) return;
    viewer.scrollIntoView({ behavior: "smooth", block: "center" });
    const buttons = Array.from(viewer.querySelectorAll<HTMLButtonElement>(".heatmap-tabs button"));
    const idx = heatmapLabels.indexOf(label);
    if (idx >= 0 && buttons[idx]) buttons[idx].click();
  }

  const eyeLabel = { left: "左眼", right: "右眼", unknown: "未知" }[task.eye_side];

  return (
    <div>
      <div className="report-head">
        <div>
          <h1 style={{ fontSize: 22 }}>分析报告</h1>
          <div className="report-meta" style={{ marginTop: 6 }}>
            <span>
              任务编号 <b className="mono">{task.id}</b>
            </span>
            <span>
              创建时间 <b>{fmt(task.created_at)}</b>
            </span>
            <span>
              完成时间 <b>{fmt(task.completed_at)}</b>
            </span>
          </div>
          <div className="report-meta" style={{ marginTop: 4 }}>
            <span>
              模型 <b>{result.model_name}</b>
            </span>
            <span>
              版本 <b>{result.model_version}</b>
            </span>
            <span>
              运行模式 <b>{result.mode === "mock" ? "模拟（mock）" : "真实（real）"}</b>
            </span>
            <span>
              眼别 <b>{eyeLabel}</b>
            </span>
          </div>
        </div>
        <div className="row no-print">
          <ModeBadge mode={result.mode} />
          <StatusBadge status={task.status} />
          <button className="btn btn-sm" onClick={() => window.print()}>
            打印 / 保存为 PDF
          </button>
          <Link className="btn btn-sm btn-ghost" to="/history">
            返回历史
          </Link>
        </div>
      </div>

      {result.is_mock && (
        <div className="mock-banner" style={{ marginBottom: 16 }}>
          <span className="ico">!</span>
          <span>
            <b>模拟分析，非真实模型结果。</b> 本报告中的分类分数、热力图、分割图、结构指标与知识来源均为固定/示例数据，
            仅用于流程与界面演示，不能用于临床诊断。
          </span>
        </div>
      )}

      {!result.is_mock && result.module_statuses.some((m) => m.status === "missing" || m.status === "not_integrated") && (
        <div className="info-banner" style={{ marginBottom: 16 }}>
          <b>真实模型已运行；部分可选模块尚未接入。</b>
          未接入模块仅在状态栏标记为“未接入/缺失”，不展示模拟热力图、分割图、杯盘比或知识来源。
        </div>
      )}

      <div className="report-grid">
        {/* 左列：图像证据 */}
        <div className="report-col">
          <div className="card">
            <div className="card-header">
              <h3>原始图像与图像证据</h3>
            </div>
            <div ref={imageViewerRef}>
              <ImageViewer original={original} heatmaps={heatmaps} segmentation={segmentation} />
            </div>
          </div>

          {heatmaps.length > 0 ? (
            heatmaps.map((h) => (
              <div className="card card-pad" key={h.id}>
                <div className="section-title">
                  <span className="dot" />
                  模型关注区域（Grad-CAM）
                </div>
                <div className="row" style={{ marginBottom: 6 }}>
                  <b>{h.label_zh || h.label || "热力图"}</b>
                  {h.label && <span className="mono hint">{h.label}</span>}
                  {h.exploratory && <span className="badge badge-warn">exploratory</span>}
                  {h.calibrated_probability != null && h.calibrated_probability < 0.5 && (
                    <span className="badge badge-warn" title="已做温度校准；阈值判定使用 raw_logit">
                      低置信
                    </span>
                  )}
                  {h.is_mock && <span className="badge badge-mock">模拟</span>}
                </div>
                <div className="hint" title="已做温度校准；阈值判定使用 raw_logit">
                  校准概率 {h.calibrated_probability == null ? "—" : h.calibrated_probability.toFixed(3)}
                  {" · "}阈值 τ=
                  {h.threshold_probability == null ? "—" : h.threshold_probability.toFixed(3)}
                  {" · "}方法 {h.method_detail || h.method || "Grad-CAM"}
                </div>
                {h.note && (
                  <div className="warn-text" style={{ marginTop: 6 }}>
                    {h.note}
                  </div>
                )}

              </div>
            ))
          ) : (
            <div className="card card-pad">
              <div className="section-title">
                <span className="dot" />
                模型关注区域（Grad-CAM）
              </div>
              <div className="warn-text">未生成解释：本次未产出 Grad-CAM 热力图，不显示占位图。</div>
            </div>
          )}

          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              结构指标与模块状态
            </div>
            <div className="metric-grid">
              <div className="metric">
                <div className="label">杯盘比 (CDR)</div>
                <div className={`value ${structuralUnavailable || structural?.cup_disc_ratio == null ? "null" : ""}`}>
                  {structuralUnavailable ? "未接入" : structural?.cup_disc_ratio == null ? "— 未测量" : structural.cup_disc_ratio}
                </div>
              </div>
              <div className="metric">
                <div className="label">盘沿面积比</div>
                <div className={`value ${structuralUnavailable || structural?.rim_area_ratio == null ? "null" : ""}`}>
                  {structuralUnavailable ? "未接入" : structural?.rim_area_ratio == null ? "— 未测量" : structural.rim_area_ratio}
                </div>
              </div>
            </div>
            {result.structural_metrics?.note && (
              <div className="warn-text" style={{ marginTop: 10 }}>
                {result.structural_metrics.note}
              </div>
            )}
            <div className="divider" style={{ margin: "14px 0" }} />
            <div className="module-status-list">
              {result.module_statuses.map((m) => (
                <div key={m.name} className="module-status">
                  <ModuleStateBadge state={m.status} />
                  <span className="ms-name">{m.name}</span>
                  <span className="ms-msg">{m.message}</span>
                </div>
              ))}
            </div>
            {result.quality_result && (
              <div className="warn-text" style={{ marginTop: 10 }}>
                图像质量检查：{result.quality_result.message}
              </div>
            )}
          </div>
        </div>

        {/* 右列：摘要、发现、报告段落、局限 */}
        <div className="report-col">
          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              分析摘要
            </div>
            <div className="hint">模型摘要（9 标签多标签）</div>
            <div className="predict-class">{result.prediction.class_label}</div>
            <div className="score-row" style={{ marginTop: 6 }}>
              <span className="score-big">
                {result.prediction.score == null ? "—" : result.prediction.score.toFixed(2)}
              </span>
              <span className="badge badge-muted">最高校准概率（仅展示）</span>
            </div>
            <div className="score-meaning">{result.prediction.score_meaning}</div>
            {result.prediction.labels.length > 0 && (
              <div style={{ marginTop: 14 }}>
                <div className="hint" style={{ marginBottom: 8 }}>
                  9 个标签独立 sigmoid。主列显示 calibrated_probability（温度校准后概率），仅用于跨标签排序与展示；
                  阳性判定使用阈值 τ，τ 定义在 raw 概率空间（raw_probability 与 τ 直接比较），不受温度校准影响，故判定旁标注的 raw 值与 τ 可直接核对。
                </div>
                <div className="label-table">
                  {result.prediction.labels.map((item) => (
                    <div
                      id={`label-row-${item.code}`}
                      className={"label-row" + (item.positive ? " positive" : "")}
                      key={item.code}
                      style={
                        jumpLabelCode === item.code
                          ? { outline: "2px solid #2a7fb8", outlineOffset: 2 }
                          : undefined
                      }
                    >
                      <div className="label-name">
                        <b>{item.label}</b>
                        <span className="mono hint">{item.code}</span>
                        {item.exploratory && <span className="badge badge-warn">exploratory</span>}
                      </div>
                      <div className="label-values">
                        <span className="label-prob" title="已做温度校准；阈值判定使用 raw_logit">
                          {item.calibrated_probability == null ? "—" : item.calibrated_probability.toFixed(3)}
                        </span>
                        <span className="hint">
                          阈值 τ={item.threshold_probability == null ? "—" : item.threshold_probability.toFixed(3)}
                        </span>
                        <span className={item.positive ? "badge badge-warn" : "badge badge-muted"}>
                          {item.positive ? "阳性" : "未达阈值"}
                          {item.raw_probability != null && item.threshold_probability != null
                            ? `（raw ${item.raw_probability.toFixed(3)} ${item.positive ? ">" : "<"} τ ${item.threshold_probability.toFixed(3)}）`
                            : ""}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              结构化发现
            </div>
            {result.findings.length === 0 && <div className="muted">暂无结构化发现。</div>}
            {result.findings.map((f) => (
              <div
                key={f.id}
                className={"finding" + (f.evidence_ids.length ? " clickable" : "")}
                onClick={() => f.evidence_ids.length && selectEvidence(f.evidence_ids[0])}
              >
                <div className="finding-title">
                  {f.title}
                  {f.is_mock && <span className="badge badge-mock">模拟</span>}
                </div>
                <div className="muted" style={{ fontSize: 13 }}>
                  {f.description}
                </div>
                {f.evidence_ids.length > 0 && (
                  <div className="evidence-chips" style={{ marginTop: 8 }}>
                    {f.evidence_ids.map((id) => (
                      <EvidenceChip
                        key={id}
                        id={id}
                        evidence={evidenceMap.get(id)}
                        active={selectedEvidence === id}
                        onClick={(e) => {
                          e.stopPropagation();
                          selectEvidence(id);
                        }}
                      />
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {llmReport ? (
            <div className="card card-pad">
              <div className="section-title" style={{ flexWrap: "wrap" }}>
                <span className="dot" />
                AI 筛查报告
                <span style={{ marginLeft: 8 }}>
                  <ReportSourceBadge source={llmReport.report_source} meta={result.llm_meta} />
                </span>
              </div>
              <p>{llmReport.summary}</p>
              <div className="hint" style={{ marginTop: 10, marginBottom: 4 }}>
                图像质量
              </div>
              <p>{llmReport.quality_note}</p>
              <div className="hint" style={{ marginTop: 10, marginBottom: 4 }}>
                本次所见
              </div>
              <FindingsList
                findings={llmReport.findings}
                recommendations={llmReport.recommendations}
                labelMap={labelMap}
                heatmapLabels={heatmapLabels}
                onJumpLabel={jumpToLabel}
                onJumpHeatmap={jumpToHeatmap}
              />
              <div className="hint" style={{ marginTop: 10, marginBottom: 4 }}>
                未检出说明
              </div>
              <p>{llmReport.negative_summary}</p>
              <DisclaimerBlock text={llmReport.disclaimer} />
            </div>
          ) : (
            <div className="card card-pad">
              <div className="section-title">
                <span className="dot" />
                报告描述
              </div>
              {result.report_sections.length === 0 && (
                <div className="muted">报告生成模块未返回内容。</div>
              )}
              {result.report_sections.map((s) => (
                <div key={s.id} className="section-block">
                  <h4>{s.title}</h4>
                  <p>{s.content}</p>
                  {s.evidence_ids.length > 0 && (
                    <div className="evidence-chips">
                      {s.evidence_ids.map((id) => (
                        <EvidenceChip
                          key={id}
                          id={id}
                          evidence={evidenceMap.get(id)}
                          active={selectedEvidence === id}
                          onClick={() => selectEvidence(id)}
                        />
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              局限性与人工复核
            </div>
            <ul className="limitations">
              {result.limitations.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
            <div className="info-banner" style={{ marginTop: 10 }}>
              本报告为辅助研究用途，须由具备资质的专业医师结合临床表现与其他检查进行人工复核，
              不构成诊断结论。
            </div>
          </div>
        </div>
      </div>

      {/* 证据详情 */}
      <div ref={evidenceRef} style={{ marginTop: 16 }}>
        {selected && (
          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              证据详情
            </div>
            <div className="evidence-detail">
              <button className="close" onClick={() => setSelectedEvidence("")} aria-label="关闭">
                ×
              </button>
              <div className="row" style={{ marginBottom: 6 }}>
                <span
                  style={{
                    width: 9,
                    height: 9,
                    borderRadius: "50%",
                    background: EVIDENCE_META[selected.type]?.color || "#8aa0a8",
                    display: "inline-block",
                  }}
                />
                <span className="badge badge-muted">{EVIDENCE_META[selected.type]?.label || selected.type}</span>
                <span className="mono hint">{selected.id}</span>
                {selected.is_mock && <span className="badge badge-mock">示例/模拟</span>}
              </div>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>{selected.title}</div>
              <div className="muted" style={{ fontSize: 13 }}>
                {selected.description}
              </div>
              <div className="hint" style={{ marginTop: 8 }}>
                {selected.artifact_id && <>关联图像附件：{selected.artifact_id}（见左侧图像叠加）。 </>}
                {selected.source_id && (
                  <>
                    关联来源：{sourceOf(selected.source_id)?.title || selected.source_id}
                    {sourceOf(selected.source_id)?.version_or_date
                      ? `（${sourceOf(selected.source_id)?.version_or_date}）`
                      : ""}
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 知识链路 */}
      <div className="card card-pad" style={{ marginTop: 16 }}>
        <div className="section-title">
          <span className="dot" />
          知识链路（图像分析结果 / 模型输出 → 知识概念 → 来源资料 → 报告描述）
        </div>
        <KnowledgeChain nodes={result.knowledge_nodes} edges={result.knowledge_edges} />
        {result.sources.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <div className="section-title" style={{ fontSize: 13 }}>
              来源资料
            </div>
            {result.sources.map((s) => (
              <div key={s.id} className="edge-item">
                <b>{s.title}</b>
                {s.version_or_date && <span className="muted"> · {s.version_or_date}</span>}
                {s.is_mock && <span className="badge badge-mock" style={{ marginLeft: 8 }}>示例来源</span>}
                {s.url && (
                  <>
                    {" "}
                    · <a href={s.url} target="_blank" rel="noreferrer">链接</a>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="footnote">
        说明：本平台输出 9 个彼此独立的标签概率，不是互斥单分类，也不等同于临床确诊。
        阳性判定使用验证集确定的 raw-logit 阈值；csc 为 exploratory。热力图、知识来源如未接入则明确标记缺失，不以模拟内容冒充真实结果。
        IDRID train/val 已参与训练，只有官方 test 103 张为 holdout，不构成严格 unseen-dataset external validation。
        图片像素内可能含可识别文字，EXIF 清理不等于完整脱敏。
      </div>

      <div className="row no-print" style={{ marginTop: 16 }}>
        <button className="btn" onClick={() => navigate("/history")}>
          返回历史任务
        </button>
        <button className="btn btn-ghost" onClick={() => navigate("/")}>
          新建分析
        </button>
      </div>
    </div>
  );
}

function EvidenceChip({
  id,
  evidence,
  active,
  onClick,
}: {
  id: string;
  evidence: Evidence | undefined;
  active: boolean;
  onClick: (e: MouseEvent) => void;
}) {
  const meta = evidence ? EVIDENCE_META[evidence.type] : undefined;
  const label = evidence ? shortLabel(evidence) : id.slice(-8);
  return (
    <button className={"evidence-chip" + (active ? " active" : "")} onClick={onClick} title={id}>
      <span className="dot-type" style={{ background: active ? "#fff" : meta?.color || "#8aa0a8" }} />
      {label}
    </button>
  );
}

function shortLabel(e: Evidence): string {
  const t = e.title || e.id;
  return t.length > 18 ? t.slice(0, 18) + "…" : t;
}

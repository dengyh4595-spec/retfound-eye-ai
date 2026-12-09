import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { EyeSide, RunMode, TaskStatus } from "../types";

const MAX_MB = 20;
const ALLOWED = ["image/jpeg", "image/png"];
const ALLOWED_EXT = [".jpg", ".jpeg", ".png"];

type Phase = "idle" | "uploading" | "analyzing" | "failed";

export function UploadPage() {
  const navigate = useNavigate();
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [eyeSide, setEyeSide] = useState<EyeSide>("unknown");
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [status, setStatus] = useState<TaskStatus | "">("");
  const [currentStep, setCurrentStep] = useState("");
  const [error, setError] = useState("");
  const [taskId, setTaskId] = useState("");
  const [exampleLoading, setExampleLoading] = useState(false);
  const [runMode, setRunMode] = useState<RunMode | null>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    return () => {
      cancelled.current = true;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  useEffect(() => {
    let alive = true;
    api
      .health()
      .then((h) => {
        if (alive) setRunMode(h.run_mode);
      })
      .catch(() => {
        if (alive) setRunMode(null);
      });
    return () => {
      alive = false;
    };
  }, []);

  function validate(f: File): string {
    const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
    if (!ALLOWED.includes(f.type) && !ALLOWED_EXT.includes(ext)) {
      return "仅支持 JPG、JPEG、PNG 格式的眼底彩照。";
    }
    if (f.size > MAX_MB * 1024 * 1024) {
      return `文件大小超过 ${MAX_MB}MB 上限，请压缩后重试。`;
    }
    return "";
  }

  function pick(f: File | undefined) {
    if (!f) return;
    const err = validate(f);
    if (err) {
      setError(err);
      return;
    }
    setError("");
    setFile(f);
    setPhase("idle");
    setStatus("");
    setCurrentStep("");
    setTaskId("");
    const url = URL.createObjectURL(f);
    setPreviewUrl((old) => {
      if (old) URL.revokeObjectURL(old);
      return url;
    });
  }

  function removeFile() {
    setFile(null);
    setPreviewUrl((old) => {
      if (old) URL.revokeObjectURL(old);
      return "";
    });
    setPhase("idle");
    setStatus("");
    setCurrentStep("");
    setTaskId("");
    setError("");
  }

  async function poll(taskIdValue: string) {
    for (let i = 0; i < 240; i++) {
      if (cancelled.current) return;
      await new Promise((r) => setTimeout(r, 1200));
      try {
        const t = await api.getAnalysis(taskIdValue);
        if (cancelled.current) return;
        setStatus(t.status);
        setCurrentStep(t.current_step);
        if (t.status === "completed") {
          navigate(`/reports/${t.id}`);
          return;
        }
        if (t.status === "failed") {
          setPhase("failed");
          setError(t.error_message || "分析失败，请重试。");
          return;
        }
      } catch (err) {
        setPhase("failed");
        setError(err instanceof Error ? err.message : "查询任务状态失败。");
        return;
      }
    }
    setPhase("failed");
    setError("分析耗时过长，请稍后在历史任务中查看。");
  }

  async function start() {
    if (!file) {
      setError("请先选择一张眼底彩照。");
      return;
    }
    setError("");
    setPhase("uploading");
    setStatus("queued");
    setCurrentStep("上传图片中…");
    try {
      const image = await api.uploadImage(file, eyeSide);
      setCurrentStep("创建分析任务…");
      const task = await api.createAnalysis(image.id, eyeSide);
      setTaskId(task.id);
      setPhase("analyzing");
      setStatus("queued");
      setCurrentStep("已排队");
      void poll(task.id);
    } catch (err) {
      setPhase("failed");
      setError(err instanceof ApiError ? err.message : "上传或创建任务失败，请重试。");
    }
  }

  async function retry() {
    if (!taskId) {
      void start();
      return;
    }
    setError("");
    setPhase("analyzing");
    try {
      await api.retry(taskId);
      setStatus("queued");
      setCurrentStep("已重新排队");
      void poll(taskId);
    } catch (err) {
      setPhase("failed");
      setError(err instanceof ApiError ? err.message : "重试失败。");
    }
  }

  async function openExample() {
    setExampleLoading(true);
    setError("");
    try {
      const { task_id } = await api.getExample();
      navigate(`/reports/${task_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "打开示例报告失败。");
    } finally {
      setExampleLoading(false);
    }
  }

  const busy = phase === "uploading" || phase === "analyzing";

  return (
    <div>
      <div className="page-head">
        <h1>上传分析</h1>
        <p>
          上传一张眼底彩照，平台将执行 9 标签多标签分类，并给出每个标签的校准概率、验证集阈值判定与可用证据。
          当前为演示版本：分析结果为模拟输出，不能用于临床诊断。
        </p>
      </div>

      <div className="upload-grid">
        <div className="card">
          <div className="card-header">
            <h3>① 选择眼底彩照</h3>
          </div>
          <div className="card-body">
            {error && <div className="alert alert-error">{error}</div>}

            {!file ? (
              <label
                className={"dropzone" + (dragging ? " dragging" : "")}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  pick(e.dataTransfer.files?.[0]);
                }}
                style={{ display: "block" }}
              >
                <div className="dz-icon">🖼️</div>
                <div className="dz-title">拖拽图片到此处，或点击选择文件</div>
                <div className="dz-sub">支持 JPG / JPEG / PNG，单张不超过 {MAX_MB}MB</div>
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                  style={{ display: "none" }}
                  onChange={(e) => pick(e.target.files?.[0])}
                />
              </label>
            ) : (
              <div className="preview-card">
                <img className="preview-thumb" src={previewUrl} alt="预览" />
                <div className="preview-meta">
                  <div className="file-name" title={file.name}>
                    {file.name}
                  </div>
                  <div className="hint">{(file.size / 1024 / 1024).toFixed(2)} MB</div>
                  <div className="row" style={{ marginTop: 10 }}>
                    <button className="btn btn-sm" onClick={removeFile} disabled={busy}>
                      移除
                    </button>
                    <label className="btn btn-sm" style={{ cursor: busy ? "not-allowed" : "pointer" }}>
                      重新选择
                      <input
                        type="file"
                        accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                        style={{ display: "none" }}
                        disabled={busy}
                        onChange={(e) => pick(e.target.files?.[0])}
                      />
                    </label>
                  </div>
                </div>
              </div>
            )}

            <div className="field" style={{ marginTop: 18 }}>
              <label htmlFor="eye-side">眼别</label>
              <select id="eye-side" value={eyeSide} onChange={(e) => setEyeSide(e.target.value as EyeSide)} disabled={busy}>
                <option value="unknown">未知</option>
                <option value="left">左眼</option>
                <option value="right">右眼</option>
              </select>
            </div>

            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn btn-primary btn-lg" onClick={start} disabled={busy || !file}>
                {busy ? "分析中…" : "开始分析"}
              </button>
              {phase === "failed" && (
                <button className="btn btn-lg" onClick={retry}>
                  重试
                </button>
              )}
            </div>

            {busy && (
              <div className="steps">
                <div className="step-row">
                  <span className="spinner" />
                  当前状态：{status === "queued" ? "排队中" : status === "processing" ? "处理中" : "处理中"}
                  {currentStep ? ` · ${currentStep}` : ""}
                </div>
                <div className="hint">分析为异步任务，完成后会自动跳转到报告页。</div>
              </div>
            )}
          </div>
        </div>

        <div className="stack">
          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              处理流程
            </div>
            <ol className="limitations" style={{ color: "var(--text-soft)" }}>
              <li>上传并校验图片（真实内容 + 尺寸/像素上限）</li>
              <li>创建异步分析任务</li>
              <li>图像质量检查（第一版未接入）</li>
              <li>9 标签多标签分类（真实模型推理；演示模式为示例数据）</li>
              <li>生成模型关注区域热力图（Grad-CAM）</li>
              <li>检索知识图谱（未接入时标记 missing）</li>
              <li>生成结构化报告并保存</li>
            </ol>
          </div>

          <div className="card card-pad">
            <div className="section-title">
              <span className="dot" />
              不知道如何开始？
            </div>
            <p className="hint" style={{ marginBottom: 12 }}>
              可以直接打开一份示例报告，查看完整的报告页面、图像证据叠加与知识链路演示。
              示例使用合成的占位眼底图，不是真实患者照片。
            </p>
            <button className="btn" onClick={openExample} disabled={exampleLoading}>
              {exampleLoading ? "加载中…" : "查看示例报告 →"}
            </button>
          </div>

          {runMode === "mock" && (
            <div className="mock-banner">
              <span className="ico">!</span>
              <span>
                本平台当前为模拟模式（mock）：分类分数、热力图、分割图与知识来源均为固定/示例数据，
                仅用于流程与界面演示。
              </span>
            </div>
          )}
          {runMode === "real" && (
            <div className="hint">
              当前为真实模型推理：9 标签分类、Grad-CAM 热力图与报告均来自真实模型；未接入的模块会明确标注“未接入”，不会以模拟内容填充。
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

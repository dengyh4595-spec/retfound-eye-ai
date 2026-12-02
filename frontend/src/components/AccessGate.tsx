import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth";

export function AccessGate({ children }: { children: ReactNode }) {
  const { token, login } = useAuth();
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  if (token) return <>{children}</>;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const t = value.trim();
    if (!t) {
      setError("请输入演示访问口令。");
      return;
    }
    setChecking(true);
    setError("");
    try {
      await api.verifyToken(t);
      login(t);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("口令无效，请重试。演示口令见项目 README。");
      } else {
        setError(err instanceof Error ? err.message : "校验失败，请稍后重试。");
      }
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="gate">
      <div className="gate-card">
        <div className="brand">
          <span className="brand-mark">瞳</span>
          <span style={{ marginLeft: 8 }}>瞳知</span>
        </div>
        <p className="gate-desc">
          眼底多病辅助筛查与证据可视化平台（演示）。本平台受演示访问口令保护，
          API 与图片访问使用同一口令。
        </p>
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="access-token">演示访问口令</label>
            <input
              id="access-token"
              type="password"
              autoFocus
              placeholder="请输入访问口令"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          </div>
          {error && <div className="alert alert-error">{error}</div>}
          <button className="btn btn-primary btn-lg" type="submit" disabled={checking} style={{ width: "100%" }}>
            {checking ? "校验中…" : "进入平台"}
          </button>
        </form>
        <p className="hint" style={{ marginTop: 16 }}>
          提示：默认演示口令见项目根目录 README / .env.example 中的 DEMO_ACCESS_TOKEN。
          部署到公网前请务必修改为强口令。
        </p>
      </div>
    </div>
  );
}

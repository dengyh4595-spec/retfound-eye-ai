// 统一 API 客户端：携带演示访问口令、统一错误解析、受控资源 URL 拼接。

import type {
  AnalysisResult,
  EyeSide,
  HealthOut,
  ImageOut,
  Task,
  TaskListOut,
  TaskStatus,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE || "/api/v1";
const TOKEN_KEY = "tongzhi_token";

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}
export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}
export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  form?: FormData;
  token?: string | null;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const token = opts.token !== undefined ? opts.token : getToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.form) {
    body = opts.form;
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method: opts.method || "GET",
      headers,
      body,
    });
  } catch {
    throw new ApiError("network_error", "无法连接服务器，请检查网络后重试。", 0);
  }

  if (resp.status === 401) {
    clearToken();
    window.dispatchEvent(new Event("tongzhi-unauthorized"));
  }

  if (resp.status === 204) {
    return undefined as T;
  }

  const text = await resp.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!resp.ok) {
    const errObj = (data as { error?: { code?: string; message?: string } })?.error;
    throw new ApiError(
      errObj?.code || "http_error",
      errObj?.message || `请求失败（HTTP ${resp.status}）`,
      resp.status,
    );
  }
  return data as T;
}

export const api = {
  health: () => request<HealthOut>("/health"),

  verifyToken: async (token: string): Promise<boolean> => {
    await request<TaskListOut>("/analyses?page=1&page_size=1", { token });
    return true;
  },

  uploadImage: (file: File, eyeSide: EyeSide): Promise<ImageOut> => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("eye_side", eyeSide);
    return request<ImageOut>("/images", { method: "POST", form: fd });
  },

  createAnalysis: (imageId: string, eyeSide?: EyeSide): Promise<Task> =>
    request<Task>("/analyses", {
      method: "POST",
      body: { image_id: imageId, eye_side: eyeSide ?? null },
    }),

  listAnalyses: (page = 1, pageSize = 10, status?: TaskStatus | ""): Promise<TaskListOut> => {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (status) params.set("status", status);
    return request<TaskListOut>(`/analyses?${params.toString()}`);
  },

  getAnalysis: (id: string): Promise<Task> => request<Task>(`/analyses/${id}`),

  getResult: (id: string): Promise<AnalysisResult> =>
    request<AnalysisResult>(`/analyses/${id}/result`),

  retry: (id: string): Promise<Task> =>
    request<Task>(`/analyses/${id}/retry`, { method: "POST" }),

  deleteAnalysis: (id: string): Promise<void> =>
    request<void>(`/analyses/${id}`, { method: "DELETE" }),

  getExample: (): Promise<{ task_id: string }> =>
    request<{ task_id: string }>("/analyses/example"),
};

// 受控资源（图片/附件）URL：追加 token 查询参数供 <img> 使用。
export function assetUrl(path: string): string {
  const token = getToken();
  if (!token) return path;
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}token=${encodeURIComponent(token)}`;
}

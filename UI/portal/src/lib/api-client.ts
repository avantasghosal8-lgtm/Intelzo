// Client-side fetch wrapper — every call goes through the same-origin
// /api/backend/* proxy (app/api/backend/[...path]/route.ts), never directly
// to the FastAPI backend, so the session JWT never needs to reach browser JS.
export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`/api/backend${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });

  if (!resp.ok) {
    const detail = await resp
      .json()
      .then((body: { detail?: string }) => body.detail ?? resp.statusText)
      .catch(() => resp.statusText);
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json() as Promise<T>;
}

async function requestForm<T>(path: string, form: FormData): Promise<T> {
  // No explicit Content-Type here — fetch derives the correct
  // `multipart/form-data; boundary=...` header from the FormData body
  // itself. Setting it manually (as `request()`'s default does) would
  // strip the boundary and break the upload.
  const resp = await fetch(`/api/backend${path}`, { method: "POST", body: form });
  if (!resp.ok) {
    const detail = await resp
      .json()
      .then((body: { detail?: string }) => body.detail ?? resp.statusText)
      .catch(() => resp.statusText);
    throw new ApiError(resp.status, detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  postForm: <T>(path: string, form: FormData) => requestForm<T>(path, form),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

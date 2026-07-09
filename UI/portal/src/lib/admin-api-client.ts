// Client-side fetch wrapper for platform-admin pages — mirrors
// lib/api-client.ts exactly, except every call goes through
// /api/platform-admin/backend/* (the platform-admin cookie's own BFF proxy)
// instead of /api/backend/*. Kept as a separate module rather than a
// parameter on the tenant `api` object so a platform-admin page can never
// accidentally send a tenant-scoped request, or vice versa.
export class AdminApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`/api/platform-admin/backend${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });

  if (!resp.ok) {
    const detail = await resp
      .json()
      .then((body: { detail?: string }) => body.detail ?? resp.statusText)
      .catch(() => resp.statusText);
    throw new AdminApiError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json() as Promise<T>;
}

export const adminApi = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

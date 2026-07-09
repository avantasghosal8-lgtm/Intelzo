// Server-only helper for calling the FastAPI backend directly from Server
// Components/Route Handlers, with the session JWT attached from the
// httpOnly cookie. Client-side TanStack Query hooks never use this file —
// they go through app/api/backend/[...path]/route.ts instead, so the JWT
// never reaches browser JS.
//
// `cache: "no-store"` on every call, no exceptions: this app is multi-tenant,
// and Next.js's fetch Data Cache could otherwise serve one tenant's
// server-rendered data to a different tenant's request in some deployment
// configurations. Getting this wrong here is a cross-tenant leak, not just
// a staleness bug.
import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "./constants";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export class BackendError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(`Backend request failed (${status}): ${detail}`);
    this.status = status;
    this.detail = detail;
  }
}

export async function backendFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const cookieStore = await cookies();
  const token = cookieStore.get(SESSION_COOKIE)?.value;

  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  return fetch(`${BACKEND_URL}${path}`, { ...init, headers, cache: "no-store" });
}

/** Parses JSON on success; throws BackendError (status + detail) otherwise. */
export async function backendJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const resp = await backendFetch(path, init);
  if (!resp.ok) {
    const detail = await resp
      .json()
      .then((body: { detail?: string }) => body.detail ?? resp.statusText)
      .catch(() => resp.statusText);
    throw new BackendError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json() as Promise<T>;
}

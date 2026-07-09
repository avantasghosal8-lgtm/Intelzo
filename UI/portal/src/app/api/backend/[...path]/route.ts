// Catch-all proxy to the FastAPI backend (document/Phases/phase-3-portal-and-embed.md's
// BFF pattern): every client-side TanStack Query call goes through this
// same-origin route instead of hitting the backend directly, so the
// session JWT (read from the httpOnly cookie here, server-side) never
// reaches browser JS and no CORS configuration is needed for portal traffic.
import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

import { SESSION_COOKIE } from "@/lib/constants";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

async function proxy(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  const { path } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get(SESSION_COOKIE)?.value;

  const targetUrl = `${BACKEND_URL}/${path.join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers.set("Content-Type", contentType);
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  const resp = await fetch(targetUrl, {
    method: request.method,
    headers,
    // arrayBuffer, not .text() — a multipart/form-data body (Knowledge Base
    // file uploads) can carry arbitrary binary bytes (PDF/DOCX/XLSX); .text()
    // UTF-8-decodes the body and silently corrupts any byte sequence that
    // isn't valid UTF-8, mangling the uploaded file before it ever reaches
    // the backend. Same byte-faithful principle as the response side below.
    body: hasBody ? await request.arrayBuffer() : undefined,
    // Multi-tenant app: never let this proxy's own response be cached
    // and replayed across tenants (see lib/backend-server.ts's docstring).
    cache: "no-store",
  });

  // arrayBuffer (not .text()) keeps the passthrough byte-faithful — .text()
  // would strip the UTF-8 BOM the CSV export deliberately includes for Excel.
  const responseBody = await resp.arrayBuffer();
  const responseHeaders: Record<string, string> = {
    "Content-Type": resp.headers.get("content-type") ?? "application/json",
  };
  const disposition = resp.headers.get("content-disposition");
  if (disposition) {
    responseHeaders["Content-Disposition"] = disposition;
  }
  return new NextResponse(responseBody, { status: resp.status, headers: responseHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };

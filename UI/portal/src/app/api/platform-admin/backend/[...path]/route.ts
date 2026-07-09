// Same BFF proxy pattern as app/api/backend/[...path]/route.ts, reading the
// platform-admin cookie instead of the tenant one — this is the only route
// a platform-admin page's client-side TanStack Query hooks ever call, so
// the platform-admin JWT never reaches browser JS either.
import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

import { PLATFORM_ADMIN_SESSION_COOKIE } from "@/lib/constants";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

async function proxy(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  const { path } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get(PLATFORM_ADMIN_SESSION_COOKIE)?.value;

  const targetUrl = `${BACKEND_URL}/admin/${path.join("/")}${request.nextUrl.search}`;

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
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
  });

  const responseBody = await resp.arrayBuffer();
  return new NextResponse(responseBody, {
    status: resp.status,
    headers: { "Content-Type": resp.headers.get("content-type") ?? "application/json" },
  });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };

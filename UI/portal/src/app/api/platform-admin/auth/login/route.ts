import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { PLATFORM_ADMIN_SESSION_COOKIE, SESSION_COOKIE_MAX_AGE_SECONDS } from "@/lib/constants";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  const body = await request.json();

  const resp = await fetch(`${BACKEND_URL}/admin/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });

  if (!resp.ok) {
    const detail = await resp
      .json()
      .then((b: { detail?: string }) => b.detail ?? "Login failed")
      .catch(() => "Login failed");
    return NextResponse.json({ detail }, { status: resp.status });
  }

  const { access_token: accessToken } = await resp.json();

  const cookieStore = await cookies();
  cookieStore.set(PLATFORM_ADMIN_SESSION_COOKIE, accessToken, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_COOKIE_MAX_AGE_SECONDS,
  });

  return NextResponse.json({ ok: true });
}

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { PLATFORM_ADMIN_SESSION_COOKIE } from "./constants";

export interface AdminMeResponse {
  admin_id: string;
  email: string;
}

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

/** The platform-admin equivalent of lib/auth-server.ts's requireUser() —
 * validates the platform-admin JWT against the backend (not just checking
 * the cookie is present) and redirects to the *admin* login, never the
 * tenant one. */
export async function requireAdmin(): Promise<AdminMeResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get(PLATFORM_ADMIN_SESSION_COOKIE)?.value;
  if (!token) {
    redirect("/platform-admin/login");
  }

  const resp = await fetch(`${BACKEND_URL}/admin/me`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!resp.ok) {
    redirect("/platform-admin/login");
  }
  return resp.json();
}

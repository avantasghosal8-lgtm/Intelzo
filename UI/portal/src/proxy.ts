// Next.js 16 renamed `middleware.ts` -> `proxy.ts` (functionality unchanged).
// Cheap, cookie-presence-only gate — this is an optimistic redirect, not the
// real auth check. The actual check is every backend route's own
// require_role/get_current_user (Backend/api/app/auth.py); (app)/layout.tsx
// additionally calls GET /me server-side as a belt-and-suspenders check.
import { NextRequest, NextResponse } from "next/server";

import { SESSION_COOKIE } from "@/lib/constants";

export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has(SESSION_COOKIE);

  if (!hasSession) {
    const loginUrl = new URL("/login", request.url);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  // /platform-admin/* is excluded here too — it's a structurally separate
  // identity (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
  // §3a) with its own cookie/session, gated by its own layout
  // (app/platform-admin/(admin)/layout.tsx), not this tenant-JWT check.
  matcher: ["/((?!login|platform-admin|api|_next/static|_next/image|favicon.ico).*)"],
};

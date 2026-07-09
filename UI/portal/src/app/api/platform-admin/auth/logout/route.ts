import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { PLATFORM_ADMIN_SESSION_COOKIE } from "@/lib/constants";

export async function POST() {
  const cookieStore = await cookies();
  cookieStore.delete(PLATFORM_ADMIN_SESSION_COOKIE);
  return NextResponse.json({ ok: true });
}

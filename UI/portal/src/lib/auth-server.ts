import { redirect } from "next/navigation";

import type { MeResponse } from "@/types/api";

import { BackendError, backendJson } from "./backend-server";

/** Belt-and-suspenders alongside proxy.ts's cookie-presence check — this
 * one actually validates the JWT against the backend and gets the caller's
 * role for nav gating. */
export async function requireUser(): Promise<MeResponse> {
  try {
    return await backendJson<MeResponse>("/me");
  } catch (e) {
    if (e instanceof BackendError && e.status === 401) {
      redirect("/login");
    }
    throw e;
  }
}

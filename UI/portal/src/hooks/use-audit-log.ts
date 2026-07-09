import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { AuditLogEntry } from "@/types/api";

const KEY = ["audit-log"];

export function useAuditLog() {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<AuditLogEntry[]>("/audit-log") });
}

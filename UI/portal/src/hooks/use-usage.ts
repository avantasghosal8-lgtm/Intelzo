import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { UsageDaily, UsageSummary } from "@/types/api";

export function useUsageDaily(from?: string, to?: string) {
  const params = new URLSearchParams();
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  const qs = params.toString();

  return useQuery({
    queryKey: ["usage-daily", from, to],
    queryFn: () => api.get<UsageDaily>(`/usage/daily${qs ? `?${qs}` : ""}`),
  });
}

export function useUsageSummary() {
  return useQuery({ queryKey: ["usage-summary"], queryFn: () => api.get<UsageSummary>("/usage/summary") });
}

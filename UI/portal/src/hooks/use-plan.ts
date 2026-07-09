import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { PlanUsage } from "@/types/api";

export function usePlanUsage() {
  return useQuery({ queryKey: ["plan-usage"], queryFn: () => api.get<PlanUsage>("/plan") });
}

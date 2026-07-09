import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { adminApi } from "@/lib/admin-api-client";
import type { PlanCatalogEntry, PlanCatalogInput } from "@/types/api";

const PLANS_KEY = ["admin-plans"];

export function useAdminPlans() {
  return useQuery({ queryKey: PLANS_KEY, queryFn: () => adminApi.get<PlanCatalogEntry[]>("/plans") });
}

export function useCreateAdminPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PlanCatalogInput) => adminApi.post<PlanCatalogEntry>("/plans", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: PLANS_KEY }),
  });
}

export function useUpdateAdminPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<PlanCatalogInput> & { is_active?: boolean } }) =>
      adminApi.patch<PlanCatalogEntry>(`/plans/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: PLANS_KEY }),
  });
}

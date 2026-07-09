import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { adminApi } from "@/lib/admin-api-client";
import type { AdminTenant, Subscription } from "@/types/api";

const TENANTS_KEY = ["admin-tenants"];

export function useAdminTenants() {
  return useQuery({ queryKey: TENANTS_KEY, queryFn: () => adminApi.get<AdminTenant[]>("/tenants") });
}

export function useAssignTenantPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tenantId, planId }: { tenantId: string; planId: string }) =>
      adminApi.post<Subscription>(`/tenants/${tenantId}/plan`, { plan_id: planId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: TENANTS_KEY }),
  });
}

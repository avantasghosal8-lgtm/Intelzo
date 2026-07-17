import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Tenant, TenantHolidays } from "@/types/api";

const KEY = ["tenant"];

export function useTenant() {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<Tenant>("/tenant") });
}

export function useUpdateTenant() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name?: string; embed_allowed_origins?: string[]; holidays?: TenantHolidays }) =>
      api.patch<Tenant>("/tenant", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

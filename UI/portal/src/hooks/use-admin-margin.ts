import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { adminApi } from "@/lib/admin-api-client";
import type { Invoice, MarginReport } from "@/types/api";

export function useAdminMargin(month?: string) {
  return useQuery({
    queryKey: ["admin-margin", month ?? "current"],
    queryFn: () => adminApi.get<MarginReport>(`/margin${month ? `?month=${month}` : ""}`),
  });
}

export function useAdminInvoices(month?: string) {
  return useQuery({
    queryKey: ["admin-invoices", month ?? "current"],
    queryFn: () => adminApi.get<Invoice[]>(`/invoices${month ? `?month=${month}` : ""}`),
  });
}

export function useUpdateInvoiceStatus(month?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: "issued" | "paid" }) =>
      adminApi.patch<Invoice>(`/invoices/${id}`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-invoices", month ?? "current"] }),
  });
}

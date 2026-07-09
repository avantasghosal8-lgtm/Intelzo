import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { DidPoolNumber, OutboundCall } from "@/types/api";

const AVAILABLE_KEY = ["did-pool", "available"];
const MINE_KEY = ["did-pool", "mine"];

export function useAvailableNumbers() {
  return useQuery({
    queryKey: AVAILABLE_KEY,
    queryFn: () => api.get<DidPoolNumber[]>("/did-pool/available"),
  });
}

export function useMyNumbers() {
  return useQuery({
    queryKey: MINE_KEY,
    queryFn: () => api.get<DidPoolNumber[]>("/did-pool/mine"),
  });
}

function useInvalidatePool() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: AVAILABLE_KEY });
    qc.invalidateQueries({ queryKey: MINE_KEY });
  };
}

export function useAssignNumber() {
  const invalidate = useInvalidatePool();
  return useMutation({
    mutationFn: (number: string) => api.post<DidPoolNumber>(`/did-pool/${encodeURIComponent(number)}/assign`),
    onSuccess: invalidate,
  });
}

export function useReleaseNumber() {
  const invalidate = useInvalidatePool();
  return useMutation({
    mutationFn: (number: string) => api.post(`/did-pool/${encodeURIComponent(number)}/release`),
    onSuccess: invalidate,
  });
}

export function useCreateOutboundCall() {
  return useMutation({
    mutationFn: (body: { endpoint_id: string; to_number: string }) =>
      api.post<OutboundCall>("/outbound-calls", body),
  });
}

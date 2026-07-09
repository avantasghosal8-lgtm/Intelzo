import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { TelephonyEndpoint } from "@/types/api";

const KEY = ["telephony-endpoints"];

export function useTelephonyEndpoints() {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<TelephonyEndpoint[]>("/telephony-endpoints") });
}

export function useCreateEndpoint() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      kind: string;
      address?: string;
      voice_config_id: string;
      call_flow_id: string;
      direction?: string;
    }) => api.post<TelephonyEndpoint>("/telephony-endpoints", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useUpdateEndpoint() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: { voice_config_id?: string; call_flow_id?: string; direction?: string; status?: string };
    }) => api.patch<TelephonyEndpoint>(`/telephony-endpoints/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useDeleteEndpoint() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/telephony-endpoints/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

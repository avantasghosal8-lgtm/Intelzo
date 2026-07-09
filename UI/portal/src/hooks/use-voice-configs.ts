import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { VoiceConfig, VoiceConfigInput } from "@/types/api";

const KEY = ["voice-configs"];

export function useVoiceConfigs() {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<VoiceConfig[]>("/voice-configs") });
}

export function useCreateVoiceConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: VoiceConfigInput) => api.post<VoiceConfig>("/voice-configs", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useUpdateVoiceConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: VoiceConfigInput }) =>
      api.patch<VoiceConfig>(`/voice-configs/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useDeleteVoiceConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/voice-configs/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

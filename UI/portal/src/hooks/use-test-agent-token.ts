import { useMutation } from "@tanstack/react-query";

import { api } from "@/lib/api-client";

export interface EmbedTokenResponse {
  livekit_url: string;
  token: string;
  room: string;
}

export function useTestAgentToken() {
  return useMutation({
    mutationFn: (endpointId: string) =>
      api.post<EmbedTokenResponse>(`/test-agent-token?endpoint_id=${endpointId}`),
  });
}

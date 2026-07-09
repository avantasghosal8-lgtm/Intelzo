import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { VoiceCatalogEntry } from "@/types/api";

export function useVoices(provider?: string) {
  return useQuery({
    queryKey: ["voices", provider],
    queryFn: () => api.get<VoiceCatalogEntry[]>(`/voices${provider ? `?provider=${provider}` : ""}`),
  });
}

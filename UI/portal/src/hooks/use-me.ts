import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { MeResponse } from "@/types/api";

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<MeResponse>("/me"),
    staleTime: Infinity,
  });
}

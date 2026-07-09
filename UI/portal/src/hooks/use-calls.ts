import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "@/lib/api-client";
import type { Call, CallAnalysis, CallCapture, PaginatedCalls, TranscriptItem } from "@/types/api";

export interface CallFilters {
  status?: string;
  q?: string;
  transcriptQ?: string;
  from?: string;
  to?: string;
  sort?: string;
  page: number;
  pageSize: number;
}

export function buildCallParams(filters: Omit<CallFilters, "page" | "pageSize">): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.q) params.set("q", filters.q);
  if (filters.transcriptQ) params.set("transcript_q", filters.transcriptQ);
  if (filters.from) params.set("from", filters.from);
  if (filters.to) params.set("to", filters.to);
  if (filters.sort) params.set("sort", filters.sort);
  return params;
}

export function useCalls(filters: CallFilters) {
  const params = buildCallParams(filters);
  params.set("page", String(filters.page));
  params.set("page_size", String(filters.pageSize));

  return useQuery({
    queryKey: ["calls", filters],
    queryFn: () => api.get<PaginatedCalls>(`/calls?${params.toString()}`),
    // Keep showing the previous page while the next one loads — no skeleton
    // flash on every pagination/sort click.
    placeholderData: keepPreviousData,
  });
}

export function useCall(callId: string) {
  return useQuery({
    queryKey: ["calls", callId],
    queryFn: () => api.get<Call>(`/calls/${callId}`),
  });
}

export function useTranscript(callId: string) {
  return useQuery({
    queryKey: ["calls", callId, "transcript"],
    queryFn: () => api.get<TranscriptItem[]>(`/calls/${callId}/transcript`),
  });
}

export function useRecordingUrl(callId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["calls", callId, "recording-url"],
    queryFn: () => api.get<{ url: string }>(`/calls/${callId}/recording-url`),
    enabled,
    retry: false,
  });
}

export function useCallAnalysis(callId: string) {
  return useQuery({
    queryKey: ["calls", callId, "analysis"],
    queryFn: async () => {
      try {
        return await api.get<CallAnalysis>(`/calls/${callId}/analysis`);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
  });
}

// Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
// §6d): the "Captured details" card — 404 (no capture for this call, e.g. a
// prompt-type flow or a workflow call that never collected anything) reads
// as "nothing to show", same 404-as-null pattern as useCallAnalysis above.
export function useCallCapture(callId: string) {
  return useQuery({
    queryKey: ["calls", callId, "capture"],
    queryFn: async () => {
      try {
        return await api.get<CallCapture>(`/calls/${callId}/capture`);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
  });
}

export function useReanalyzeCall() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (callId: string) => api.post<CallAnalysis>(`/calls/${callId}/reanalyze`),
    onSuccess: (_data, callId) => qc.invalidateQueries({ queryKey: ["calls", callId, "analysis"] }),
  });
}

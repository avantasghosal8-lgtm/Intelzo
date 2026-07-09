import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { CallFlow, FlowJson, FlowSimulateResult, FlowValidateResult } from "@/types/api";

const KEY = ["call-flows"];

export function useCallFlows() {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<CallFlow[]>("/call-flows") });
}

export function useCallFlow(id: string) {
  return useQuery({
    queryKey: [...KEY, id],
    queryFn: () => api.get<CallFlow>(`/call-flows/${id}`),
    enabled: !!id,
  });
}

export function useCreateCallFlow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; flow_json: CallFlow["flow_json"] }) =>
      api.post<CallFlow>("/call-flows", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useUpdateCallFlow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: { name: string; flow_json: CallFlow["flow_json"] } }) =>
      api.patch<CallFlow>(`/call-flows/${id}`, body),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: KEY });
      qc.invalidateQueries({ queryKey: [...KEY, vars.id] });
    },
  });
}

export function usePublishCallFlow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<CallFlow>(`/call-flows/${id}/publish`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useNewDraftCallFlow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<CallFlow>(`/call-flows/${id}/new-draft`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useValidateCallFlow() {
  return useMutation({
    mutationFn: (flow_json: FlowJson) =>
      api.post<FlowValidateResult>("/call-flows/validate", { flow_json }),
  });
}

export interface SimulateArgs {
  callFlowId: string;
  sessionId: string | null;
  message: string | null;
}

export function useSimulateCallFlow() {
  return useMutation({
    mutationFn: ({ callFlowId, sessionId, message }: SimulateArgs) =>
      api.post<FlowSimulateResult>(`/call-flows/${callFlowId}/simulate`, {
        session_id: sessionId,
        message,
      }),
  });
}

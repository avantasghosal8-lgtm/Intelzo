import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type {
  ActionRun,
  Automation,
  Connector,
  ConnectorTestRunResult,
  ConnectorType,
  CurlImportResult,
  DbSchema,
} from "@/types/api";

const CONNECTORS_KEY = ["connectors"];
const AUTOMATIONS_KEY = ["automations"];

export interface ConnectorInput {
  type: ConnectorType;
  name: string;
  config: Record<string, unknown>;
  credentials?: Record<string, unknown> | null;
}

export function useConnectors() {
  return useQuery({ queryKey: CONNECTORS_KEY, queryFn: () => api.get<Connector[]>("/connectors") });
}

export function useCreateConnector() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ConnectorInput) => api.post<Connector>("/connectors", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: CONNECTORS_KEY }),
  });
}

export function useUpdateConnector() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: ConnectorInput }) =>
      api.patch<Connector>(`/connectors/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: CONNECTORS_KEY }),
  });
}

export function useDeleteConnector() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/connectors/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: CONNECTORS_KEY }),
  });
}

export function useTestConnector() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<ActionRun>(`/connectors/${id}/test`),
    onSuccess: () => qc.invalidateQueries({ queryKey: CONNECTORS_KEY }),
  });
}

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3d/§4b):
// the Postman-style test console — distinct from useTestConnector (the
// pre-existing canned-payload "Send test" button) so that endpoint's exact
// contract never has to change.
export function useTestRunConnector() {
  return useMutation({
    mutationFn: ({ id, operation, payload }: { id: string; operation?: string; payload: Record<string, unknown> }) =>
      api.post<ConnectorTestRunResult>(`/connectors/${id}/test-run`, { operation, payload }),
  });
}

export function useConnectorDbSchema(id: string | undefined) {
  return useQuery({
    queryKey: ["connectors", id, "db-schema"],
    queryFn: () => api.get<DbSchema>(`/connectors/${id}/db/schema`),
    enabled: !!id,
    retry: false,
  });
}

export function useCurlImport() {
  return useMutation({
    mutationFn: (command: string) => api.post<CurlImportResult>("/connectors/curl-import", { command }),
  });
}

export function useActionRuns(callId?: string) {
  return useQuery({
    queryKey: ["action-runs", callId ?? "all"],
    queryFn: () => api.get<ActionRun[]>(`/action-runs${callId ? `?call_id=${callId}` : ""}`),
  });
}

export function useAutomations() {
  return useQuery({ queryKey: AUTOMATIONS_KEY, queryFn: () => api.get<Automation[]>("/automations") });
}

export interface AutomationInput {
  name: string;
  trigger_filter: Record<string, unknown>;
  connector_id: string;
  action_template: Record<string, unknown>;
  enabled: boolean;
}

export function useCreateAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AutomationInput) => api.post<Automation>("/automations", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: AUTOMATIONS_KEY }),
  });
}

export function useUpdateAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: AutomationInput }) =>
      api.patch<Automation>(`/automations/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: AUTOMATIONS_KEY }),
  });
}

export function useDeleteAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/automations/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: AUTOMATIONS_KEY }),
  });
}

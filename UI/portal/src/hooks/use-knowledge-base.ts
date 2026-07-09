import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { KbAskResult, KbCollection, KbDocument, KbSearchResult } from "@/types/api";

const COLLECTIONS_KEY = ["kb-collections"];
const documentsKey = (collectionId: string) => ["kb-documents", collectionId];

export function useKbCollections() {
  return useQuery({ queryKey: COLLECTIONS_KEY, queryFn: () => api.get<KbCollection[]>("/kb/collections") });
}

export function useCreateKbCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; is_default?: boolean }) =>
      api.post<KbCollection>("/kb/collections", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: COLLECTIONS_KEY }),
  });
}

export function useDeleteKbCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/kb/collections/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: COLLECTIONS_KEY });
      qc.invalidateQueries({ queryKey: ["kb-documents"] });
    },
  });
}

export function useKbDocuments(collectionId: string) {
  return useQuery({
    queryKey: documentsKey(collectionId),
    queryFn: () => api.get<KbDocument[]>(`/kb/documents?collection_id=${collectionId}`),
    enabled: !!collectionId,
  });
}

export function useUploadKbDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ collectionId, file }: { collectionId: string; file: File }) => {
      const form = new FormData();
      form.append("collection_id", collectionId);
      form.append("file", file);
      return api.postForm<KbDocument>("/kb/documents", form);
    },
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: documentsKey(vars.collectionId) });
      qc.invalidateQueries({ queryKey: COLLECTIONS_KEY });
    },
  });
}

export function useDeleteKbDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/kb/documents/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb-documents"] });
      qc.invalidateQueries({ queryKey: COLLECTIONS_KEY });
    },
  });
}

export function useAskKb() {
  return useMutation({
    mutationFn: (body: { query: string; collection_ids?: string[] }) =>
      api.post<KbAskResult>("/kb/ask", body),
  });
}

export type { KbSearchResult };

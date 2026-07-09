import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { FlowVariable, Form } from "@/types/api";

const FORMS_KEY = ["forms"];

export interface FormInput {
  name: string;
  description: string;
  fields: FlowVariable[];
}

export function useForms() {
  return useQuery({ queryKey: FORMS_KEY, queryFn: () => api.get<Form[]>("/forms") });
}

export function useForm(id: string | undefined) {
  return useQuery({
    queryKey: [...FORMS_KEY, id],
    queryFn: () => api.get<Form>(`/forms/${id}`),
    enabled: !!id,
  });
}

export function useCreateForm() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FormInput) => api.post<Form>("/forms", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: FORMS_KEY }),
  });
}

export function useUpdateForm() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FormInput }) => api.patch<Form>(`/forms/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: FORMS_KEY }),
  });
}

export function useDeleteForm() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/forms/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: FORMS_KEY }),
  });
}

export function useFormCaptureCount(formId: string | undefined) {
  return useQuery({
    queryKey: [...FORMS_KEY, formId, "captures", "count"],
    queryFn: () => api.get<{ count: number }>(`/forms/${formId}/captures/count`),
    enabled: !!formId,
  });
}

"use client";

import { ClipboardList, Download, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { emptyField, FieldListEditor } from "@/components/fields/field-list-editor";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  useCreateForm,
  useDeleteForm,
  useFormCaptureCount,
  useForms,
  useUpdateForm,
  type FormInput,
} from "@/hooks/use-forms";
import { ApiError } from "@/lib/api-client";
import { formatRelative } from "@/lib/format";
import type { Form } from "@/types/api";

function emptyFormInput(): FormInput {
  return { name: "", description: "", fields: [emptyField()] };
}

function FormEditorSheet({
  open,
  onOpenChange,
  initial,
  onSave,
  saving,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initial: FormInput;
  onSave: (input: FormInput) => void;
  saving: boolean;
}) {
  // `initial` only seeds state on this component's first mount — the
  // parent remounts this whole component (via a `key` keyed on which form
  // is being edited) whenever it should show different starting data,
  // rather than trying to sync state off a changing prop mid-lifecycle.
  const [draft, setDraft] = useState<FormInput>(initial);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 overflow-y-auto sm:max-w-lg">
        <SheetHeader className="border-b">
          <SheetTitle>{initial.name ? "Edit form" : "New form"}</SheetTitle>
          <SheetDescription>
            A typed field list a tenant builds once and attaches to any flow's conversation nodes.
          </SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          <div className="space-y-1.5">
            <Label>Name</Label>
            <Input
              required
              placeholder="e.g. Booking intake"
              value={draft.name}
              onChange={(e) => setDraft((f) => ({ ...f, name: e.target.value }))}
            />
          </div>
          <div className="space-y-1.5">
            <Label>Description (optional)</Label>
            <Textarea
              rows={2}
              placeholder="Where this form is used, e.g. resort/hotel booking flows"
              value={draft.description}
              onChange={(e) => setDraft((f) => ({ ...f, description: e.target.value }))}
            />
          </div>
          <div className="space-y-1.5">
            <Label>Fields</Label>
            <FieldListEditor fields={draft.fields} onChange={(fields) => setDraft((f) => ({ ...f, fields }))} />
          </div>
        </div>
        <SheetFooter className="border-t">
          <Button
            disabled={saving || !draft.name.trim()}
            onClick={() => onSave({ ...draft, fields: draft.fields.filter((f) => f.name.trim() !== "") })}
          >
            Save
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

function FormCard({ form, onEdit }: { form: Form; onEdit: () => void }) {
  const { data: captureCount } = useFormCaptureCount(form.id);
  const deleteMutation = useDeleteForm();

  return (
    <div className="flex flex-col rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
          <ClipboardList className="size-4 text-primary" />
        </span>
        <div className="flex items-center gap-1">
          <Button size="icon-sm" variant="ghost" aria-label="Edit form" onClick={onEdit}>
            <Pencil />
          </Button>
          <ConfirmDialog
            trigger={
              <Button size="icon-sm" variant="ghost" aria-label="Delete form">
                <Trash2 />
              </Button>
            }
            title="Delete this form?"
            description={`"${form.name}" will stop being attachable to flows. Flows that already copied its fields keep working.`}
            confirmLabel="Delete"
            onConfirm={async () => {
              try {
                await deleteMutation.mutateAsync(form.id);
              } catch (err) {
                toast.error(err instanceof ApiError ? err.detail : "Failed to delete form");
                throw err;
              }
            }}
          />
        </div>
      </div>
      <h3 className="mt-3 truncate text-[14px] font-semibold">{form.name}</h3>
      {form.description && (
        <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{form.description}</p>
      )}
      <div className="mt-auto flex items-center justify-between gap-2 pt-4 text-xs text-muted-foreground">
        <span>
          {form.fields.length} field{form.fields.length === 1 ? "" : "s"} · updated{" "}
          {formatRelative(form.updated_at)}
        </span>
        <a
          href={`/api/backend/forms/${form.id}/captures/export.csv`}
          download
          className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] hover:bg-muted"
        >
          <Download className="size-3" /> {captureCount?.count ?? 0} captured
        </a>
      </div>
    </div>
  );
}

export default function FormsPage() {
  const { data: forms, isLoading } = useForms();
  const createMutation = useCreateForm();
  const updateMutation = useUpdateForm();
  const [sheetOpen, setSheetOpen] = useState(false);
  const [editing, setEditing] = useState<Form | null>(null);
  // Bumped on every "New form" click so FormEditorSheet's key changes even
  // across two back-to-back create sessions (both have editing === null,
  // so keying off editing?.id alone would reuse the same mounted instance
  // and leak the previous session's draft fields into the next one).
  const [newFormSession, setNewFormSession] = useState(0);

  function openCreate() {
    setEditing(null);
    setNewFormSession((n) => n + 1);
    setSheetOpen(true);
  }
  function openEdit(form: Form) {
    setEditing(form);
    setSheetOpen(true);
  }

  async function handleSave(input: FormInput) {
    try {
      if (editing) {
        await updateMutation.mutateAsync({ id: editing.id, body: input });
        toast.success("Form updated");
      } else {
        await createMutation.mutateAsync(input);
        toast.success("Form created");
      }
      setSheetOpen(false);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save form");
    }
  }

  const draftInput: FormInput = editing
    ? { name: editing.name, description: editing.description, fields: editing.fields }
    : emptyFormInput();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Forms"
        description="Typed field lists you build once and attach to any flow's conversation nodes."
        actions={
          <Button size="sm" onClick={openCreate}>
            <Plus data-icon="inline-start" /> New form
          </Button>
        }
      />

      {isLoading || !forms ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-36 w-full" />
          ))}
        </div>
      ) : forms.length === 0 ? (
        <EmptyState
          icon={ClipboardList}
          title="No forms yet"
          description={
            'Build a reusable set of typed fields — name, email, date, phone — once, then attach it to any flow\'s conversation nodes.'
          }
          action={
            <Button size="sm" onClick={openCreate}>
              <Plus data-icon="inline-start" /> New form
            </Button>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {forms.map((f) => (
            <FormCard key={f.id} form={f} onEdit={() => openEdit(f)} />
          ))}
        </div>
      )}

      <FormEditorSheet
        key={editing?.id ?? `new-${newFormSession}`}
        open={sheetOpen}
        onOpenChange={setSheetOpen}
        initial={draftInput}
        onSave={handleSave}
        saving={createMutation.isPending || updateMutation.isPending}
      />
    </div>
  );
}

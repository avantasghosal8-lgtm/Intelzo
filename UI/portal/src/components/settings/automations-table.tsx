"use client";

import { Plus, Trash2, Zap } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  useAutomations,
  useConnectors,
  useCreateAutomation,
  useDeleteAutomation,
  useUpdateAutomation,
  type AutomationInput,
} from "@/hooks/use-connectors";
import { ApiError } from "@/lib/api-client";
import type { Connector } from "@/types/api";

const STATUS_OPTIONS = [
  { value: "any", label: "Any outcome" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "no_answer", label: "No answer" },
];

function ActionTemplateFields({
  connector,
  template,
  onChange,
}: {
  connector: Connector | undefined;
  template: Record<string, unknown>;
  onChange: (t: Record<string, unknown>) => void;
}) {
  if (!connector) return null;
  const set = (patch: Record<string, unknown>) => onChange({ ...template, ...patch });

  if (connector.type === "email_smtp") {
    return (
      <>
        <Input
          placeholder="To (supports {{caller_number}}, {{tenant_name}})"
          value={String(template.to ?? "")}
          onChange={(e) => set({ to: e.target.value })}
        />
        <Input
          placeholder="Subject"
          value={String(template.subject ?? "")}
          onChange={(e) => set({ subject: e.target.value })}
        />
        <Textarea
          placeholder="Body"
          rows={3}
          value={String(template.body ?? "")}
          onChange={(e) => set({ body: e.target.value })}
        />
      </>
    );
  }

  if (connector.type === "sms" || connector.type === "whatsapp") {
    return (
      <>
        <Input
          placeholder="To (supports {{caller_number}})"
          value={String(template.to ?? "")}
          onChange={(e) => set({ to: e.target.value })}
        />
        <Textarea
          placeholder="Message"
          rows={3}
          value={String(template.message ?? "")}
          onChange={(e) => set({ message: e.target.value })}
        />
      </>
    );
  }

  // webhook — arbitrary JSON payload
  return (
    <Textarea
      className="font-mono text-xs"
      rows={5}
      placeholder='{"event": "call_completed", "caller": "{{caller_number}}"}'
      value={JSON.stringify(template, null, 2)}
      onChange={(e) => {
        try {
          onChange(JSON.parse(e.target.value));
        } catch {
          // ignore until valid JSON — keep typing
        }
      }}
    />
  );
}

function NewAutomationDialog({ connectors }: { connectors: Connector[] }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<AutomationInput>({
    name: "",
    trigger_filter: { status: "failed" },
    connector_id: connectors[0]?.id ?? "",
    action_template: {},
    enabled: true,
  });
  const createMutation = useCreateAutomation();
  const selectedConnector = connectors.find((c) => c.id === form.connector_id);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await createMutation.mutateAsync(form);
      toast.success("Automation created");
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to create automation");
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm"><Plus data-icon="inline-start" /> New automation</Button>} />
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>New automation</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label>Name</Label>
            <Input
              required
              placeholder="e.g. Email me every failed call"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </div>
          <div className="space-y-2">
            <Label>When a call ends with</Label>
            <Select
              value={String(form.trigger_filter.status ?? "any")}
              onValueChange={(v) => v && setForm((f) => ({ ...f, trigger_filter: { status: v } }))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {STATUS_OPTIONS.map((s) => (
                  <SelectItem key={s.value} value={s.value}>
                    {s.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Send via</Label>
            <Select
              value={form.connector_id}
              onValueChange={(v) => v && setForm((f) => ({ ...f, connector_id: v, action_template: {} }))}
            >
              <SelectTrigger>
                <SelectValue placeholder="Choose a connector" />
              </SelectTrigger>
              <SelectContent>
                {connectors.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Message</Label>
            <ActionTemplateFields
              connector={selectedConnector}
              template={form.action_template}
              onChange={(action_template) => setForm((f) => ({ ...f, action_template }))}
            />
          </div>
          <DialogFooter>
            <Button type="submit" disabled={createMutation.isPending || !form.connector_id}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function AutomationsTable() {
  const { data: automations, isLoading } = useAutomations();
  const { data: connectors } = useConnectors();
  const updateMutation = useUpdateAutomation();
  const deleteMutation = useDeleteAutomation();

  const connectorName = (id: string) => connectors?.find((c) => c.id === id)?.name ?? "Unknown connector";

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <NewAutomationDialog connectors={connectors ?? []} />
      </div>

      {isLoading || !automations ? (
        <Skeleton className="h-32 w-full" />
      ) : automations.length === 0 ? (
        <EmptyState
          icon={Zap}
          title="No automations yet"
          description={
            connectors && connectors.length === 0
              ? "Add a connector first, then create a rule like \"WhatsApp me every failed call.\""
              : 'Create a rule like "Email me every failed call."'
          }
          action={<NewAutomationDialog connectors={connectors ?? []} />}
        />
      ) : (
        <div className="divide-y rounded-xl border bg-card">
          {automations.map((a) => (
            <div key={a.id} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="text-[13px] font-medium">{a.name}</div>
                <div className="text-xs text-muted-foreground">
                  When call ends with{" "}
                  <Badge variant="outline" className="text-[10px]">
                    {String(a.trigger_filter.status ?? "any")}
                  </Badge>{" "}
                  → {connectorName(a.connector_id)}
                </div>
              </div>
              <Switch
                checked={a.enabled}
                onCheckedChange={(checked) =>
                  updateMutation.mutate({
                    id: a.id,
                    body: {
                      name: a.name,
                      trigger_filter: a.trigger_filter,
                      connector_id: a.connector_id,
                      action_template: a.action_template,
                      enabled: checked === true,
                    },
                  })
                }
              />
              <ConfirmDialog
                trigger={
                  <Button size="icon-sm" variant="ghost" aria-label="Delete automation">
                    <Trash2 className="size-3.5" />
                  </Button>
                }
                title="Delete this automation?"
                description={`"${a.name}" will stop running.`}
                confirmLabel="Delete"
                onConfirm={async () => {
                  try {
                    await deleteMutation.mutateAsync(a.id);
                  } catch (err) {
                    toast.error(err instanceof Error ? err.message : "Failed to delete");
                    throw err;
                  }
                }}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

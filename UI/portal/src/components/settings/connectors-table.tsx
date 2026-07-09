"use client";

import { CircleCheck, Database, Globe, Mail, MessageSquare, Pencil, Phone, Plus, Radar, Send, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ConnectorEditorSheet } from "@/components/settings/connector-editor-sheet";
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
import {
  useConnectors,
  useCreateConnector,
  useDeleteConnector,
  useTestConnector,
  type ConnectorInput,
} from "@/hooks/use-connectors";
import { ApiError } from "@/lib/api-client";
import { formatRelative } from "@/lib/format";
import type { Connector, ConnectorType } from "@/types/api";

const TYPE_META: Record<ConnectorType, { label: string; icon: typeof Mail }> = {
  webhook: { label: "Webhook", icon: Globe },
  email_smtp: { label: "Email (SMTP)", icon: Mail },
  sms: { label: "SMS", icon: MessageSquare },
  whatsapp: { label: "WhatsApp", icon: Phone },
  api_lookup: { label: "API lookup", icon: Radar },
  database: { label: "Database", icon: Database },
};

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3/§4):
// api_lookup and database connectors get a deeper post-creation editor
// (operations/queries, test console, schema browser) — see
// connector-editor-sheet.tsx.
const CONFIGURABLE_TYPES = new Set<ConnectorType>(["api_lookup", "database"]);

function emptyForm(type: ConnectorType): ConnectorInput {
  return { type, name: "", config: {}, credentials: {} };
}

function ConnectorFields({
  form,
  onChange,
}: {
  form: ConnectorInput;
  onChange: (form: ConnectorInput) => void;
}) {
  const setConfig = (patch: Record<string, unknown>) => onChange({ ...form, config: { ...form.config, ...patch } });
  const setCreds = (patch: Record<string, unknown>) =>
    onChange({ ...form, credentials: { ...form.credentials, ...patch } });

  if (form.type === "webhook") {
    return (
      <>
        <div className="space-y-2">
          <Label>URL</Label>
          <Input
            required
            placeholder="https://your-system.example.com/webhook"
            value={String(form.config.url ?? "")}
            onChange={(e) => setConfig({ url: e.target.value })}
          />
        </div>
        <div className="space-y-2">
          <Label>Signing secret (optional)</Label>
          <Input
            type="password"
            placeholder="Used to sign X-Intelzo-Signature"
            onChange={(e) => setCreds({ secret: e.target.value })}
          />
        </div>
      </>
    );
  }

  if (form.type === "email_smtp") {
    return (
      <>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <Label>SMTP host</Label>
            <Input required value={String(form.config.host ?? "")} onChange={(e) => setConfig({ host: e.target.value })} />
          </div>
          <div className="space-y-2">
            <Label>Port</Label>
            <Input
              type="number"
              value={String(form.config.port ?? 587)}
              onChange={(e) => setConfig({ port: Number(e.target.value) })}
            />
          </div>
        </div>
        <div className="space-y-2">
          <Label>From address</Label>
          <Input
            required
            placeholder="bookings@yourbusiness.com"
            value={String(form.config.from_email ?? "")}
            onChange={(e) => setConfig({ from_email: e.target.value })}
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <Label>Username</Label>
            <Input value={String(form.config.username ?? "")} onChange={(e) => setConfig({ username: e.target.value })} />
          </div>
          <div className="space-y-2">
            <Label>Password</Label>
            <Input type="password" onChange={(e) => setCreds({ password: e.target.value })} />
          </div>
        </div>
      </>
    );
  }

  if (form.type === "sms") {
    return (
      <>
        <div className="space-y-2">
          <Label>Provider</Label>
          <Select value={String(form.config.provider ?? "twilio")} onValueChange={(v) => v && setConfig({ provider: v })}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="twilio">Twilio</SelectItem>
              <SelectItem value="msg91">MSG91 (not yet implemented)</SelectItem>
              <SelectItem value="exotel">Exotel (not yet implemented)</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <Label>Account SID</Label>
            <Input value={String(form.config.account_sid ?? "")} onChange={(e) => setConfig({ account_sid: e.target.value })} />
          </div>
          <div className="space-y-2">
            <Label>From number</Label>
            <Input placeholder="+1…" value={String(form.config.from_number ?? "")} onChange={(e) => setConfig({ from_number: e.target.value })} />
          </div>
        </div>
        <div className="space-y-2">
          <Label>Auth token</Label>
          <Input type="password" onChange={(e) => setCreds({ auth_token: e.target.value })} />
        </div>
      </>
    );
  }

  if (form.type === "whatsapp") {
    return (
      <>
        <div className="space-y-2">
          <Label>Phone number ID</Label>
          <Input value={String(form.config.phone_number_id ?? "")} onChange={(e) => setConfig({ phone_number_id: e.target.value })} />
        </div>
        <div className="space-y-2">
          <Label>Access token</Label>
          <Input type="password" onChange={(e) => setCreds({ access_token: e.target.value })} />
        </div>
      </>
    );
  }

  // api_lookup and database are handled by NewConnectorDialog with a plain
  // "configure after creating" hint instead — see ApiConnectionFields /
  // DatabaseConnectionFields in connector-fields.tsx, used from the
  // Configure panel (connector-editor-sheet.tsx) once the connector exists.
  return null;
}

function NewConnectorDialog({ onCreated }: { onCreated?: (connector: Connector) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<ConnectorInput>(emptyForm("webhook"));
  const createMutation = useCreateConnector();
  const configurable = CONFIGURABLE_TYPES.has(form.type);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const created = await createMutation.mutateAsync(form);
      toast.success("Connector created");
      setOpen(false);
      setForm(emptyForm("webhook"));
      onCreated?.(created);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to create connector");
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        setOpen(v);
        if (v) setForm(emptyForm("webhook"));
      }}
    >
      <DialogTrigger render={<Button size="sm"><Plus data-icon="inline-start" /> New connector</Button>} />
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>New connector</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label>Name</Label>
            <Input
              required
              placeholder="e.g. Booking confirmations"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </div>
          <div className="space-y-2">
            <Label>Type</Label>
            <Select
              value={form.type}
              onValueChange={(v) => v && setForm(emptyForm(v as ConnectorType))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(TYPE_META) as ConnectorType[]).map((t) => (
                  <SelectItem key={t} value={t}>
                    {TYPE_META[t].label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {configurable ? (
            <p className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground">
              You&apos;ll set up the connection right after creating this — paste a curl command or
              fill in the details manually, from its Configure panel.
            </p>
          ) : (
            <ConnectorFields form={form} onChange={setForm} />
          )}
          <DialogFooter>
            <Button type="submit" disabled={createMutation.isPending}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ConnectorCard({ connector }: { connector: Connector }) {
  const meta = TYPE_META[connector.type];
  const Icon = meta.icon;
  const testMutation = useTestConnector();
  const deleteMutation = useDeleteConnector();
  const [editorOpen, setEditorOpen] = useState(false);
  const configurable = CONFIGURABLE_TYPES.has(connector.type);

  async function handleTest() {
    try {
      const run = await testMutation.mutateAsync(connector.id);
      if (run.status === "sent") toast.success("Test send succeeded");
      else toast.error(run.error ?? "Test send failed");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Test failed");
    }
  }

  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
            <Icon className="size-4 text-primary" />
          </span>
          <div>
            <div className="text-[13px] font-medium">{connector.name}</div>
            <div className="text-xs text-muted-foreground">{meta.label}</div>
          </div>
        </div>
        {connector.last_test_at && (
          <Badge variant={connector.last_test_ok ? "secondary" : "destructive"} className="gap-1 text-[10px]">
            {connector.last_test_ok && <CircleCheck className="size-3" />}
            {connector.last_test_ok ? "Tested OK" : "Test failed"}
          </Badge>
        )}
      </div>
      {connector.credentials_preview && (
        <div className="mt-2 font-mono text-xs text-muted-foreground">key {connector.credentials_preview}</div>
      )}
      <div className="mt-3 flex items-center gap-2 border-t pt-3">
        <Button size="sm" variant="outline" className="flex-1" onClick={handleTest} disabled={testMutation.isPending}>
          <Send data-icon="inline-start" /> Send test
        </Button>
        {configurable && (
          <Button size="icon-sm" variant="outline" aria-label="Configure connector" onClick={() => setEditorOpen(true)}>
            <Pencil />
          </Button>
        )}
        <ConfirmDialog
          trigger={
            <Button size="icon-sm" variant="outline" aria-label="Delete connector">
              <Trash2 />
            </Button>
          }
          title="Delete this connector?"
          description={`"${connector.name}" will stop working in any flow or automation using it.`}
          confirmLabel="Delete"
          onConfirm={async () => {
            try {
              await deleteMutation.mutateAsync(connector.id);
            } catch (err) {
              toast.error(err instanceof Error ? err.message : "Failed to delete");
              throw err;
            }
          }}
        />
      </div>
      {connector.last_test_at && (
        <p className="mt-2 text-[11px] text-muted-foreground">Last tested {formatRelative(connector.last_test_at)}</p>
      )}
      {configurable && (
        <ConnectorEditorSheet connector={connector} open={editorOpen} onOpenChange={setEditorOpen} />
      )}
    </div>
  );
}

export function ConnectorsTable() {
  const { data: connectors, isLoading } = useConnectors();
  // Auto-open the Configure panel right after creating an api_lookup/database
  // connector — resolved by id (not the raw create response) each render so
  // it always reflects the latest saved config, same as ConnectorCard below.
  const [configuringId, setConfiguringId] = useState<string | null>(null);
  const configuring = connectors?.find((c) => c.id === configuringId) ?? null;

  function handleCreated(connector: Connector) {
    if (CONFIGURABLE_TYPES.has(connector.type)) setConfiguringId(connector.id);
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <NewConnectorDialog onCreated={handleCreated} />
      </div>
      {isLoading || !connectors ? (
        <Skeleton className="h-40 w-full" />
      ) : connectors.length === 0 ? (
        <EmptyState
          icon={Globe}
          title="No connectors yet"
          description="Add an email, SMS, WhatsApp, webhook, API-lookup, or database connector to use in flows and automations."
          action={<NewConnectorDialog onCreated={handleCreated} />}
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {connectors.map((c) => (
            <ConnectorCard key={c.id} connector={c} />
          ))}
        </div>
      )}
      {configuring && (
        <ConnectorEditorSheet
          connector={configuring}
          open={!!configuring}
          onOpenChange={(v) => {
            if (!v) setConfiguringId(null);
          }}
        />
      )}
    </div>
  );
}

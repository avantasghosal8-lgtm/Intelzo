"use client";

import { ChevronDown, ChevronRight, Database, Loader2, Plus, Send, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ApiConnectionFields, DatabaseConnectionFields } from "@/components/settings/connector-fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  useConnectorDbSchema,
  useCurlImport,
  useTestRunConnector,
  useUpdateConnector,
  type ConnectorInput,
} from "@/hooks/use-connectors";
import { ApiError } from "@/lib/api-client";
import type { ApiOperation, Connector, DbQuery } from "@/types/api";

/** Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3/§4):
 * the Postman-grade operations editor (api_lookup) / saved-queries editor
 * (database) plus a live test console — everything a tenant needs to go
 * from "created a connector" to "actually wired a working integration"
 * without leaving the portal. Only rendered once a connector exists (it
 * needs a real `id` to call /test-run and /db/schema against); creation
 * itself stays the simple flow ConnectorsTable's dialog already has. */
export function ConnectorEditorSheet({
  connector,
  open,
  onOpenChange,
}: {
  connector: Connector;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const isApiLookup = connector.type === "api_lookup";
  const isDatabase = connector.type === "database";

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 overflow-y-auto sm:max-w-xl">
        <SheetHeader className="border-b">
          <SheetTitle>{connector.name}</SheetTitle>
          <SheetDescription>
            {isApiLookup && "Named operations, auth, and a live test console for this API connector."}
            {isDatabase && "Saved queries, schema browser, and a live test console for this database connector."}
            {!isApiLookup && !isDatabase && "Connector details."}
          </SheetDescription>
        </SheetHeader>
        <div className="flex-1 overflow-y-auto p-4">
          {isApiLookup && <ApiLookupEditor connector={connector} />}
          {isDatabase && <DatabaseEditor connector={connector} />}
          {!isApiLookup && !isDatabase && (
            <p className="text-sm text-muted-foreground">
              This connector type is configured from the card on the Connectors page.
            </p>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

// -- api_lookup: operations editor -----------------------------------------

function operationsFrom(config: Record<string, unknown>): ApiOperation[] {
  const ops = config.operations;
  return Array.isArray(ops) ? (ops as ApiOperation[]) : [];
}

function emptyOperation(): ApiOperation {
  return { name: "", method: "GET", url: "", query: [], body_mode: "none" };
}

function ApiLookupEditor({ connector }: { connector: Connector }) {
  const [operations, setOperations] = useState<ApiOperation[]>(operationsFrom(connector.config));
  const [curlText, setCurlText] = useState("");
  const [curlOpen, setCurlOpen] = useState(false);
  const [connForm, setConnForm] = useState<ConnectorInput>({
    type: connector.type,
    name: connector.name,
    config: connector.config,
    credentials: {},
  });
  const updateMutation = useUpdateConnector();
  const curlImport = useCurlImport();

  function updateOp(i: number, patch: Partial<ApiOperation>) {
    setOperations((ops) => ops.map((o, idx) => (idx === i ? { ...o, ...patch } : o)));
  }
  function removeOp(i: number) {
    setOperations((ops) => ops.filter((_, idx) => idx !== i));
  }

  async function handleSaveConnection() {
    try {
      await updateMutation.mutateAsync({
        id: connector.id,
        body: {
          type: connector.type,
          name: connector.name,
          config: connForm.config,
          credentials: Object.keys(connForm.credentials ?? {}).length > 0 ? connForm.credentials : null,
        },
      });
      toast.success("Connection saved");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save connection");
    }
  }

  async function handleSaveOperations() {
    try {
      await updateMutation.mutateAsync({
        id: connector.id,
        body: {
          type: connector.type,
          name: connector.name,
          config: { ...connector.config, operations },
        } as ConnectorInput,
      });
      toast.success("Operations saved");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save operations");
    }
  }

  async function handleCurlImport() {
    try {
      const result = await curlImport.mutateAsync(curlText);
      setOperations((ops) => [
        ...ops,
        {
          name: `op_${ops.length + 1}`,
          method: result.method,
          url: result.url,
          headers: result.headers,
          body_mode: result.body_mode,
          body: result.body,
          body_raw: result.body_raw ?? undefined,
        },
      ]);
      setCurlText("");
      setCurlOpen(false);
      toast.success("Imported as a new operation — rename it, then Save");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Couldn't parse that curl command");
    }
  }

  return (
    <Tabs defaultValue="connection">
      <TabsList>
        <TabsTrigger value="connection">Connection</TabsTrigger>
        <TabsTrigger value="operations">Operations ({operations.length})</TabsTrigger>
        <TabsTrigger value="test">Test console</TabsTrigger>
      </TabsList>

      <TabsContent value="connection" className="space-y-3 pt-4">
        <p className="text-xs text-muted-foreground">
          The base URL, method, and auth this connector falls back to when a Lookup node doesn&apos;t
          pick a named operation below.
        </p>
        <ApiConnectionFields form={connForm} onChange={setConnForm} />
        <Button type="button" size="sm" disabled={updateMutation.isPending} onClick={handleSaveConnection}>
          Save connection
        </Button>
      </TabsContent>

      <TabsContent value="operations" className="space-y-3 pt-4">
        <p className="text-xs text-muted-foreground">
          Named request shapes a Lookup node can pick by name. A connector with none falls back to
          its single URL/method above (Settings card) as an implicit &quot;default&quot; operation.
        </p>

        <div className="rounded-lg border p-2.5">
          <button
            type="button"
            className="flex w-full items-center gap-1.5 text-xs font-medium"
            onClick={() => setCurlOpen((v) => !v)}
          >
            {curlOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
            <Wand2 className="size-3.5" /> Import from curl
          </button>
          {curlOpen && (
            <div className="mt-2 space-y-2">
              <Textarea
                rows={4}
                className="font-mono text-xs"
                placeholder={`curl -X POST https://api.example.com/v1/bookings \\\n  -H 'Authorization: Bearer tok' \\\n  -d '{"room": "deluxe"}'`}
                value={curlText}
                onChange={(e) => setCurlText(e.target.value)}
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!curlText.trim() || curlImport.isPending}
                onClick={handleCurlImport}
              >
                {curlImport.isPending ? <Loader2 className="animate-spin" data-icon="inline-start" /> : null}
                Parse &amp; add operation
              </Button>
            </div>
          )}
        </div>

        {operations.map((op, i) => (
          <div key={i} className="space-y-2 rounded-lg border p-2.5">
            <div className="flex items-center gap-2">
              <Input
                className="font-mono"
                placeholder="operation_name"
                value={op.name}
                onChange={(e) => updateOp(i, { name: e.target.value })}
              />
              <Select value={op.method} onValueChange={(v) => v && updateOp(i, { method: v })}>
                <SelectTrigger size="sm" className="w-28 shrink-0">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                    <SelectItem key={m} value={m}>
                      {m}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label="Remove operation"
                onClick={() => removeOp(i)}
              >
                <Trash2 />
              </Button>
            </div>
            <Input
              placeholder="https://your-system.example.com/v1/rooms/{{room_type}}/availability"
              className="font-mono text-xs"
              value={op.url ?? ""}
              onChange={(e) => updateOp(i, { url: e.target.value })}
            />
            <div className="space-y-1.5">
              <Label className="text-xs font-normal text-muted-foreground">
                Query params (one <code>key=value</code> per line — values support {"{{variable}}"})
              </Label>
              <Textarea
                rows={2}
                className="font-mono text-xs"
                placeholder={"date={{preferred_date}}\nadults={{party_size}}"}
                value={(op.query ?? []).map((q) => `${q.key}=${q.value}`).join("\n")}
                onChange={(e) =>
                  updateOp(i, {
                    query: e.target.value
                      .split("\n")
                      .map((line) => line.trim())
                      .filter(Boolean)
                      .map((line) => {
                        const [key, ...rest] = line.split("=");
                        return { key: key.trim(), value: rest.join("=").trim() };
                      }),
                  })
                }
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs font-normal text-muted-foreground">
                JSON body (only for POST/PUT/PATCH — leave blank for none)
              </Label>
              <Textarea
                rows={3}
                className="font-mono text-xs"
                placeholder={'{\n  "guest_name": "{{customer_name}}"\n}'}
                value={op.body_mode === "json" ? JSON.stringify(op.body ?? {}, null, 2) : ""}
                onChange={(e) => {
                  const text = e.target.value.trim();
                  if (!text) {
                    updateOp(i, { body_mode: "none", body: undefined });
                    return;
                  }
                  try {
                    updateOp(i, { body_mode: "json", body: JSON.parse(text) });
                  } catch {
                    // Leave body_mode as-is until the JSON parses — the
                    // textarea keeps the user's in-progress (invalid) text
                    // since we don't overwrite `value` from a failed parse.
                  }
                }}
              />
            </div>
          </div>
        ))}

        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setOperations((ops) => [...ops, emptyOperation()])}>
            <Plus data-icon="inline-start" /> Add operation
          </Button>
          <Button type="button" size="sm" disabled={updateMutation.isPending} onClick={handleSaveOperations}>
            Save operations
          </Button>
        </div>
      </TabsContent>

      <TabsContent value="test" className="pt-4">
        <TestConsole connector={connector} operationNames={operations.map((o) => o.name).filter(Boolean)} />
      </TabsContent>
    </Tabs>
  );
}

// -- database: queries editor + schema browser -----------------------------

function queriesFrom(config: Record<string, unknown>): DbQuery[] {
  const qs = config.queries;
  return Array.isArray(qs) ? (qs as DbQuery[]) : [];
}

function emptyQuery(): DbQuery {
  return { name: "", sql: "", params: [], is_write: false };
}

function DatabaseEditor({ connector }: { connector: Connector }) {
  const [queries, setQueries] = useState<DbQuery[]>(queriesFrom(connector.config));
  const [connForm, setConnForm] = useState<ConnectorInput>({
    type: connector.type,
    name: connector.name,
    config: connector.config,
    credentials: {},
  });
  const updateMutation = useUpdateConnector();

  function updateQuery(i: number, patch: Partial<DbQuery>) {
    setQueries((qs) => qs.map((q, idx) => (idx === i ? { ...q, ...patch } : q)));
  }
  function removeQuery(i: number) {
    setQueries((qs) => qs.filter((_, idx) => idx !== i));
  }

  async function handleSaveConnection() {
    try {
      await updateMutation.mutateAsync({
        id: connector.id,
        body: {
          type: connector.type,
          name: connector.name,
          config: connForm.config,
          credentials: Object.keys(connForm.credentials ?? {}).length > 0 ? connForm.credentials : null,
        },
      });
      toast.success("Connection saved");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save connection");
    }
  }

  async function handleSaveQueries() {
    try {
      await updateMutation.mutateAsync({
        id: connector.id,
        body: {
          type: connector.type,
          name: connector.name,
          config: { ...connector.config, queries },
        } as ConnectorInput,
      });
      toast.success("Queries saved");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save queries");
    }
  }

  return (
    <Tabs defaultValue="connection">
      <TabsList>
        <TabsTrigger value="connection">Connection</TabsTrigger>
        <TabsTrigger value="queries">Queries ({queries.length})</TabsTrigger>
        <TabsTrigger value="schema">Schema</TabsTrigger>
        <TabsTrigger value="test">Test console</TabsTrigger>
      </TabsList>

      <TabsContent value="connection" className="space-y-3 pt-4">
        <DatabaseConnectionFields form={connForm} onChange={setConnForm} />
        <Button type="button" size="sm" disabled={updateMutation.isPending} onClick={handleSaveConnection}>
          Save connection
        </Button>
      </TabsContent>

      <TabsContent value="queries" className="space-y-3 pt-4">
        <p className="text-xs text-muted-foreground">
          Named bind-parameterized queries — never raw string interpolation. A read-only query
          must start with SELECT/WITH; a write query needs both <code>allow_writes</code> on this
          connector and <code>is_write</code> here.
        </p>
        {queries.map((q, i) => (
          <div key={i} className="space-y-2 rounded-lg border p-2.5">
            <div className="flex items-center gap-2">
              <Input
                className="font-mono"
                placeholder="query_name"
                value={q.name}
                onChange={(e) => updateQuery(i, { name: e.target.value })}
              />
              <div className="flex shrink-0 items-center gap-1.5">
                <Switch
                  checked={q.is_write ?? false}
                  onCheckedChange={(checked) => updateQuery(i, { is_write: checked === true })}
                />
                <Label className="text-xs font-normal text-muted-foreground">Write</Label>
              </div>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label="Remove query"
                onClick={() => removeQuery(i)}
              >
                <Trash2 />
              </Button>
            </div>
            <Textarea
              rows={3}
              className="font-mono text-xs"
              placeholder={"SELECT room_type, price FROM rooms WHERE date = :date AND capacity >= :party_size"}
              value={q.sql}
              onChange={(e) => updateQuery(i, { sql: e.target.value })}
            />
            <Input
              placeholder="Bind params, comma-separated: date, party_size"
              value={(q.params ?? []).join(", ")}
              onChange={(e) =>
                updateQuery(i, { params: e.target.value.split(",").map((p) => p.trim()).filter(Boolean) })
              }
            />
          </div>
        ))}
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setQueries((qs) => [...qs, emptyQuery()])}>
            <Plus data-icon="inline-start" /> Add query
          </Button>
          <Button type="button" size="sm" disabled={updateMutation.isPending} onClick={handleSaveQueries}>
            Save queries
          </Button>
        </div>
      </TabsContent>

      <TabsContent value="schema" className="pt-4">
        <SchemaBrowser connectorId={connector.id} />
      </TabsContent>

      <TabsContent value="test" className="pt-4">
        <TestConsole connector={connector} operationNames={queries.map((q) => q.name).filter(Boolean)} />
      </TabsContent>
    </Tabs>
  );
}

function SchemaBrowser({ connectorId }: { connectorId: string }) {
  const { data, isLoading, isError, error, refetch, isFetching } = useConnectorDbSchema(connectorId);
  const [openTables, setOpenTables] = useState<Set<string>>(new Set());

  function toggle(name: string) {
    setOpenTables((s) => {
      const next = new Set(s);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  return (
    <div className="space-y-3">
      <Button type="button" size="sm" variant="outline" disabled={isFetching} onClick={() => refetch()}>
        {isFetching ? <Loader2 className="animate-spin" data-icon="inline-start" /> : <Database data-icon="inline-start" />}
        {isLoading ? "Loading schema…" : "Refresh schema"}
      </Button>
      {isError && (
        <p className="text-xs text-destructive">
          {error instanceof ApiError ? error.detail : "Couldn't load the schema — check the connection details."}
        </p>
      )}
      {data && (
        <div className="max-h-80 space-y-1 overflow-y-auto rounded-lg border p-2">
          {data.tables.length === 0 && <p className="p-2 text-xs text-muted-foreground">No tables found.</p>}
          {data.tables.map((t) => {
            const key = `${t.schema_name}.${t.name}`;
            const isOpen = openTables.has(key);
            return (
              <div key={key}>
                <button
                  type="button"
                  className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs hover:bg-muted"
                  onClick={() => toggle(key)}
                >
                  {isOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                  <span className="font-mono">{t.name}</span>
                  <span className="text-muted-foreground">({t.columns.length})</span>
                </button>
                {isOpen && (
                  <div className="ml-5 space-y-0.5 border-l pl-2">
                    {t.columns.map((c) => (
                      <div key={c.name} className="flex items-center justify-between text-[11px]">
                        <span className="font-mono">{c.name}</span>
                        <span className="text-muted-foreground">{c.data_type}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// -- shared test console ----------------------------------------------------

function TestConsole({ connector, operationNames }: { connector: Connector; operationNames: string[] }) {
  const [operation, setOperation] = useState(operationNames[0] ?? "default");
  const [payloadText, setPayloadText] = useState("{}");
  const testRun = useTestRunConnector();
  const [result, setResult] = useState<Awaited<ReturnType<typeof testRun.mutateAsync>> | null>(null);

  async function handleSend() {
    let payload: Record<string, unknown>;
    try {
      payload = JSON.parse(payloadText || "{}");
    } catch {
      toast.error("Sample payload isn't valid JSON");
      return;
    }
    try {
      const res = await testRun.mutateAsync({ id: connector.id, operation: operation || undefined, payload });
      setResult(res);
      if (!res.ok) toast.error(res.error ?? "Request failed");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Test failed");
    }
  }

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <Label className="text-xs font-normal text-muted-foreground">Operation</Label>
          {operationNames.length > 0 ? (
            <Select value={operation} onValueChange={(v) => v && setOperation(v)}>
              <SelectTrigger size="sm">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {operationNames.map((n) => (
                  <SelectItem key={n} value={n}>
                    {n}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <Input value={operation} onChange={(e) => setOperation(e.target.value)} placeholder="default" />
          )}
        </div>
      </div>
      <div className="space-y-1">
        <Label className="text-xs font-normal text-muted-foreground">
          Sample payload (request template values / bind params)
        </Label>
        <Textarea
          rows={4}
          className="font-mono text-xs"
          value={payloadText}
          onChange={(e) => setPayloadText(e.target.value)}
        />
      </div>
      <Button type="button" size="sm" disabled={testRun.isPending} onClick={handleSend}>
        {testRun.isPending ? <Loader2 className="animate-spin" data-icon="inline-start" /> : <Send data-icon="inline-start" />}
        Send
      </Button>
      {result && (
        <div className="space-y-1 rounded-lg border p-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className={result.ok ? "text-success" : "text-destructive"}>
              {result.ok ? "Success" : "Failed"}
            </span>
            <span className="text-muted-foreground">{result.latency_ms.toFixed(0)} ms</span>
          </div>
          {result.error && <p className="text-xs text-destructive">{result.error}</p>}
          <pre className="max-h-64 overflow-auto rounded bg-muted p-2 text-[11px]">
            {JSON.stringify(result.response, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}

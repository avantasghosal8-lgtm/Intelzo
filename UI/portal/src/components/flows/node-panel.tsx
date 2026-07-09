"use client";

import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useConnectors } from "@/hooks/use-connectors";
import { useForms } from "@/hooks/use-forms";
import { useKbCollections } from "@/hooks/use-knowledge-base";
import { getNodeTarget, setNodeTarget } from "@/lib/flow-defaults";
import type {
  DecisionBranch,
  DecisionWhen,
  FlowNode,
  FlowVariable,
  LookupNode,
  WorkflowFlowJson,
} from "@/types/api";

import { NODE_KIND_META } from "./node-visuals";

function ActionConfigFields({
  action,
  onChange,
}: {
  action: Record<string, unknown>;
  onChange: (action: Record<string, unknown>) => void;
}) {
  const { data: connectors } = useConnectors();
  const connectorId = typeof action.connector_id === "string" ? action.connector_id : "";
  const connector = connectors?.find((c) => c.id === connectorId);

  const templateFields =
    connector?.type === "email_smtp"
      ? ["to", "subject", "body"]
      : connector?.type === "sms" || connector?.type === "whatsapp"
        ? ["to", "message"]
        : ["url_override (optional)"];

  return (
    <div className="space-y-2">
      <Label>Connector</Label>
      {!connectors || connectors.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No connectors yet — create one on Settings → Connectors.
        </p>
      ) : (
        <Select value={connectorId} onValueChange={(v) => v && onChange({ ...action, connector_id: v })}>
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
      )}
      {connector && (
        <div className="space-y-1.5 pt-1">
          {templateFields.map((field) => (
            <Input
              key={field}
              placeholder={`${field} (supports {{variables}})`}
              value={String(action[field] ?? "")}
              onChange={(e) => onChange({ ...action, [field]: e.target.value })}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** Plain string→string key/value rows — used for a Lookup node's
 * `request_template` (value supports {{variables}}) and `response_mapping`
 * (value is a declared flow-variable name to write the response field
 * into). Rendered as a growable list rather than a JSON textarea so a
 * non-technical tenant can fill it in the same way as everything else in
 * this editor. */
function KeyValueEditor({
  entries,
  keyPlaceholder,
  valuePlaceholder,
  onChange,
}: {
  entries: Record<string, string>;
  keyPlaceholder: string;
  valuePlaceholder: string;
  onChange: (entries: Record<string, string>) => void;
}) {
  const rows = Object.entries(entries);

  function updateRow(i: number, key: string, value: string) {
    const next = rows.map((r, idx) => (idx === i ? ([key, value] as [string, string]) : r));
    onChange(Object.fromEntries(next));
  }

  function removeRow(i: number) {
    onChange(Object.fromEntries(rows.filter((_, idx) => idx !== i)));
  }

  return (
    <div className="space-y-1.5">
      {rows.map(([key, value], i) => (
        <div key={i} className="flex gap-1.5">
          <Input
            className="font-mono"
            placeholder={keyPlaceholder}
            value={key}
            onChange={(e) => updateRow(i, e.target.value, value)}
          />
          <Input placeholder={valuePlaceholder} value={value} onChange={(e) => updateRow(i, key, e.target.value)} />
          <Button type="button" size="icon-sm" variant="ghost" aria-label="Remove" onClick={() => removeRow(i)}>
            <Trash2 />
          </Button>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={() => onChange({ ...entries, "": "" })}>
        <Plus data-icon="inline-start" /> Add field
      </Button>
    </div>
  );
}

function LookupConfigFields({
  node,
  variables,
  onChange,
}: {
  node: LookupNode;
  variables: FlowVariable[];
  onChange: (patch: Partial<LookupNode>) => void;
}) {
  const { data: connectors } = useConnectors();
  // Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §4d):
  // a Lookup node can point at a database connector's saved query too, not
  // just an api_lookup connector's operation.
  const lookupConnectors = connectors?.filter((c) => c.type === "api_lookup" || c.type === "database") ?? [];
  const selectedConnector = lookupConnectors.find((c) => c.id === node.connector_id);
  const operationNames = selectedConnector
    ? selectedConnector.type === "database"
      ? ((selectedConnector.config.queries as { name: string }[] | undefined) ?? []).map((q) => q.name)
      : ((selectedConnector.config.operations as { name: string }[] | undefined) ?? []).map((o) => o.name)
    : [];

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <Label>API or database connector</Label>
        {lookupConnectors.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No API-lookup or database connectors yet — create one on Settings → Connectors.
          </p>
        ) : (
          <Select
            value={node.connector_id}
            onValueChange={(v) => v && onChange({ connector_id: v, operation: "default" })}
          >
            <SelectTrigger>
              <SelectValue placeholder="Choose a connector" />
            </SelectTrigger>
            <SelectContent>
              {lookupConnectors.map((c) => (
                <SelectItem key={c.id} value={c.id}>
                  {c.name} {c.type === "database" ? "(database)" : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>

      {selectedConnector && (
        <div className="space-y-1.5">
          <Label>{selectedConnector.type === "database" ? "Saved query" : "Operation"}</Label>
          {operationNames.length > 0 ? (
            <Select value={node.operation ?? "default"} onValueChange={(v) => v && onChange({ operation: v })}>
              <SelectTrigger>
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
            <p className="text-xs text-muted-foreground">
              This connector has no named {selectedConnector.type === "database" ? "queries" : "operations"} yet
              — it uses its single default request. Add some from its Configure panel on Settings →
              Connectors.
            </p>
          )}
        </div>
      )}

      <div className="space-y-1.5">
        <Label>{selectedConnector?.type === "database" ? "Bind parameters" : "Request fields"}</Label>
        <p className="text-xs text-muted-foreground">
          {selectedConnector?.type === "database"
            ? "Bound safely to the saved query's named :parameters — never raw SQL interpolation."
            : "Sent to the connector's API."}{" "}
          Values support <code>{"{{variable}}"}</code> templates.
        </p>
        <KeyValueEditor
          entries={Object.fromEntries(Object.entries(node.request_template).map(([k, v]) => [k, String(v)]))}
          keyPlaceholder="field name"
          valuePlaceholder="e.g. {{preferred_date}}"
          onChange={(entries) => onChange({ request_template: entries })}
        />
      </div>

      <div className="space-y-1.5">
        <Label>Map the response back into variables</Label>
        <p className="text-xs text-muted-foreground">
          Left = a field in the response — a bare name (<code>available</code>) or a nested path
          (<code>data.rooms[0].price</code>). Right = which declared variable to store it in.
        </p>
        {variables.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No variables declared yet — add some from the toolbar&apos;s Variables button.
          </p>
        ) : (
          <div className="space-y-1.5">
            {Object.entries(node.response_mapping).map(([field, varName], i) => (
              <div key={i} className="flex gap-1.5">
                <Input
                  className="font-mono"
                  placeholder="response field"
                  value={field}
                  onChange={(e) => {
                    const next = Object.fromEntries(
                      Object.entries(node.response_mapping).map(([f, v], idx) => (idx === i ? [e.target.value, v] : [f, v])),
                    );
                    onChange({ response_mapping: next });
                  }}
                />
                <Select
                  value={varName}
                  onValueChange={(v) =>
                    v && onChange({ response_mapping: { ...node.response_mapping, [field]: v } })
                  }
                >
                  <SelectTrigger size="sm">
                    <SelectValue placeholder="variable" />
                  </SelectTrigger>
                  <SelectContent>
                    {variables.map((va) => (
                      <SelectItem key={va.name} value={va.name}>
                        {va.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label="Remove mapping"
                  onClick={() => {
                    const next = { ...node.response_mapping };
                    delete next[field];
                    onChange({ response_mapping: next });
                  }}
                >
                  <Trash2 />
                </Button>
              </div>
            ))}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onChange({ response_mapping: { ...node.response_mapping, "": variables[0].name } })}
            >
              <Plus data-icon="inline-start" /> Add mapping
            </Button>
          </div>
        )}
      </div>

      <div className="space-y-1.5">
        <Label>Timeout (seconds)</Label>
        <Input
          type="number"
          min={1}
          max={10}
          step={0.5}
          value={node.timeout_seconds}
          onChange={(e) => onChange({ timeout_seconds: Number(e.target.value) || 3 })}
        />
        <p className="text-xs text-muted-foreground">
          A caller never waits longer than this for the API to answer before the flow moves on to
          &quot;On error, go to&quot; below.
        </p>
      </div>
    </div>
  );
}

function KnowledgeCollectionPicker({
  selected,
  onChange,
}: {
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const { data: collections } = useKbCollections();

  if (!collections || collections.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">
        No collections yet — create one on the Knowledge page. Leaving this empty searches nothing.
      </p>
    );
  }

  return (
    <div className="flex flex-wrap gap-1.5">
      {collections.map((c) => {
        const on = selected.includes(c.id);
        return (
          <button
            key={c.id}
            type="button"
            onClick={() => onChange(on ? selected.filter((s) => s !== c.id) : [...selected, c.id])}
            className={
              on
                ? "rounded-full border border-primary bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary"
                : "rounded-full border px-2.5 py-1 text-xs text-muted-foreground hover:border-ring/40"
            }
          >
            {c.name}
          </button>
        );
      })}
    </div>
  );
}

function NextNodeSelect({
  flow,
  fromId,
  value,
  onChange,
}: {
  flow: WorkflowFlowJson;
  fromId: string;
  value: string | null;
  onChange: (target: string) => void;
}) {
  const options = flow.nodes.filter((n) => n.id !== fromId);
  return (
    <Select value={value ?? ""} onValueChange={(v) => v && onChange(v)}>
      <SelectTrigger>
        <SelectValue placeholder="Choose next node…" />
      </SelectTrigger>
      <SelectContent>
        {options.map((n) => (
          <SelectItem key={n.id} value={n.id}>
            {n.id} <span className="text-muted-foreground">({NODE_KIND_META[n.kind].label})</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function CollectVariablePicker({
  variables,
  selected,
  onChange,
}: {
  variables: FlowVariable[];
  selected: string[];
  onChange: (names: string[]) => void;
}) {
  if (variables.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">
        No variables declared yet — add some from the toolbar&apos;s Variables button.
      </p>
    );
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {variables.map((v) => {
        const on = selected.includes(v.name);
        return (
          <button
            key={v.name}
            type="button"
            onClick={() => onChange(on ? selected.filter((s) => s !== v.name) : [...selected, v.name])}
            className={
              on
                ? "rounded-full border border-primary bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary"
                : "rounded-full border px-2.5 py-1 text-xs text-muted-foreground hover:border-ring/40"
            }
          >
            {v.name}
          </button>
        );
      })}
    </div>
  );
}

function AttachFormPicker({ onAttach }: { onAttach: (fields: FlowVariable[]) => void }) {
  const { data: forms } = useForms();
  if (!forms || forms.length === 0) {
    return (
      <p className="mt-1.5 text-xs text-muted-foreground">
        No reusable forms yet — build one on the <a href="/forms" className="underline">Forms page</a>{" "}
        to attach here.
      </p>
    );
  }
  return (
    <div className="mt-1.5">
      <Select
        value=""
        onValueChange={(id) => {
          const form = forms.find((f) => f.id === id);
          if (form) onAttach(form.fields);
        }}
      >
        <SelectTrigger size="sm">
          <SelectValue placeholder="Attach a form…" />
        </SelectTrigger>
        <SelectContent>
          {forms.map((f) => (
            <SelectItem key={f.id} value={f.id}>
              {f.name} ({f.fields.length} field{f.fields.length === 1 ? "" : "s"})
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="mt-1 text-xs text-muted-foreground">
        Copies the form&apos;s fields into this flow&apos;s variables (skipping any name already
        declared) and adds them to Collect variables above.
      </p>
    </div>
  );
}

function DecisionBranchEditor({
  flow,
  nodeId,
  branches,
  onChange,
}: {
  flow: WorkflowFlowJson;
  nodeId: string;
  branches: DecisionBranch[];
  onChange: (branches: DecisionBranch[]) => void;
}) {
  const targets = flow.nodes.filter((n) => n.id !== nodeId);

  function update(i: number, patch: Partial<DecisionBranch>) {
    onChange(branches.map((b, idx) => (idx === i ? { ...b, ...patch } : b)));
  }

  function updateWhen(i: number, when: DecisionWhen) {
    update(i, { when });
  }

  return (
    <div className="space-y-3">
      {branches.map((b, i) => {
        const isDefault = b.when === "default";
        // `typeof b.when === "string"` narrows away the "default" literal
        // member first — `in` requires an object type, so checking "intent"
        // in b.when directly (without this guard) doesn't type-check against
        // the full DecisionWhen union.
        const kind = isDefault ? "default" : typeof b.when !== "string" && "intent" in b.when ? "intent" : "rule";
        return (
          <div key={i} className="space-y-2 rounded-lg border p-2.5">
            <div className="flex items-center justify-between">
              <Select
                value={kind}
                onValueChange={(v) => {
                  if (!v) return;
                  if (v === "default") updateWhen(i, "default");
                  else if (v === "intent") updateWhen(i, { intent: "" });
                  else updateWhen(i, { var: "", eq: "" });
                }}
              >
                <SelectTrigger size="sm" className="w-32">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="intent">By intent</SelectItem>
                  <SelectItem value="rule">By variable</SelectItem>
                  <SelectItem value="default">Default (fallback)</SelectItem>
                </SelectContent>
              </Select>
              {branches.length > 1 && (
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label="Remove branch"
                  onClick={() => onChange(branches.filter((_, idx) => idx !== i))}
                >
                  <Trash2 />
                </Button>
              )}
            </div>

            {kind === "intent" && typeof b.when !== "string" && "intent" in b.when && (
              <Input
                placeholder="e.g. book_appointment"
                value={b.when.intent}
                onChange={(e) => updateWhen(i, { intent: e.target.value })}
              />
            )}
            {kind === "rule" && typeof b.when !== "string" && "var" in b.when && (
              <div className="flex gap-1.5">
                <Input
                  placeholder="variable name"
                  value={b.when.var}
                  onChange={(e) => updateWhen(i, { var: e.target.value, eq: (b.when as { eq: unknown }).eq })}
                />
                <Input
                  placeholder="equals value"
                  value={String(b.when.eq ?? "")}
                  onChange={(e) => updateWhen(i, { var: (b.when as { var: string }).var, eq: e.target.value })}
                />
              </div>
            )}

            <Select value={b.to || ""} onValueChange={(v) => v && update(i, { to: v })}>
              <SelectTrigger size="sm">
                <SelectValue placeholder="Then go to…" />
              </SelectTrigger>
              <SelectContent>
                {targets.map((n) => (
                  <SelectItem key={n.id} value={n.id}>
                    {n.id}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        );
      })}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => onChange([...branches, { when: { intent: "" }, to: targets[0]?.id ?? "" }])}
      >
        <Plus data-icon="inline-start" /> Add branch
      </Button>
    </div>
  );
}

export function NodePanel({
  open,
  flow,
  node,
  readOnly = false,
  onOpenChange,
  onUpdateNode,
  onSetTarget,
  onDelete,
  onAttachForm,
}: {
  open: boolean;
  flow: WorkflowFlowJson;
  node: FlowNode | null;
  readOnly?: boolean;
  onOpenChange: (open: boolean) => void;
  onUpdateNode: (updated: FlowNode) => void;
  onSetTarget: (nodeId: string, target: string) => void;
  onDelete: (nodeId: string) => void;
  onAttachForm?: (nodeId: string, fields: FlowVariable[]) => void;
}) {
  if (!node) return null;
  const meta = NODE_KIND_META[node.kind];
  const currentTarget = getNodeTarget(flow, node);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto sm:max-w-md">
        <SheetHeader className="border-b">
          <SheetTitle className="flex items-center gap-2">
            <meta.icon className={`size-4 ${meta.color}`} />
            {meta.label} · <span className="font-mono text-sm font-normal">{node.id}</span>
          </SheetTitle>
        </SheetHeader>

        {readOnly && (
          <p className="mx-4 mt-3 rounded-md border border-dashed bg-muted/40 p-2 text-xs text-muted-foreground">
            This flow is published — create a new version to edit it.
          </p>
        )}

        <fieldset disabled={readOnly} className="m-0 space-y-4 border-0 p-4">
          {node.kind === "start" && (
            <>
              <div className="space-y-1.5">
                <Label>Greeting</Label>
                <Textarea
                  rows={3}
                  value={node.greeting}
                  onChange={(e) => onUpdateNode({ ...node, greeting: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Then go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={currentTarget} onChange={(t) => onSetTarget(node.id, t)} />
              </div>
            </>
          )}

          {node.kind === "conversation" && (
            <>
              <div className="space-y-1.5">
                <Label>Objective</Label>
                <Textarea
                  rows={3}
                  placeholder="What should the agent try to accomplish here?"
                  value={node.objective}
                  onChange={(e) => onUpdateNode({ ...node, objective: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Collect variables</Label>
                <CollectVariablePicker
                  variables={flow.variables}
                  selected={node.collect}
                  onChange={(collect) => onUpdateNode({ ...node, collect })}
                />
                {onAttachForm && <AttachFormPicker onAttach={(fields) => onAttachForm(node.id, fields)} />}
              </div>
              <div className="space-y-1.5">
                <Label>Then go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={currentTarget} onChange={(t) => onSetTarget(node.id, t)} />
              </div>
            </>
          )}

          {node.kind === "decision" && (
            <div className="space-y-1.5">
              <Label>Branches</Label>
              <DecisionBranchEditor
                flow={flow}
                nodeId={node.id}
                branches={node.branches}
                onChange={(branches) => onUpdateNode({ ...node, branches })}
              />
            </div>
          )}

          {node.kind === "knowledge" && (
            <>
              <div className="rounded-lg border border-dashed bg-muted/30 p-2.5 text-xs text-muted-foreground">
                Searches these collections for the caller&apos;s question and grounds the next step&apos;s
                reply in what it finds — live in a real call and in this simulator alike. This node
                always continues to the node below either way (found or not); add a decision node
                after it if you want to branch on whether anything was found (checks the
                <code> _knowledge_found</code> variable).
              </div>
              <div className="space-y-1.5">
                <Label>Collections to search</Label>
                <KnowledgeCollectionPicker
                  selected={node.collections}
                  onChange={(collections) => onUpdateNode({ ...node, collections })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Then go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={currentTarget} onChange={(t) => onSetTarget(node.id, t)} />
              </div>
            </>
          )}

          {node.kind === "lookup" && (
            <>
              <div className="rounded-lg border border-dashed bg-muted/30 p-2.5 text-xs text-muted-foreground">
                Hits a real-time API mid-call — e.g. &quot;is a room free on this date?&quot; — and stores
                the answer in variables a decision node can route on. Live in a real call and in this
                simulator alike.
              </div>
              <LookupConfigFields
                node={node}
                variables={flow.variables}
                onChange={(patch) => onUpdateNode({ ...node, ...patch })}
              />
              <div className="space-y-1.5">
                <Label>Then go to (success)</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={node.to} onChange={(t) => onUpdateNode({ ...node, to: t })} />
              </div>
              <div className="space-y-1.5">
                <Label>On error, go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={node.on_error} onChange={(t) => onUpdateNode({ ...node, on_error: t })} />
              </div>
            </>
          )}

          {node.kind === "action" && (
            <>
              <div className="rounded-lg border border-dashed bg-muted/30 p-2.5 text-xs text-muted-foreground">
                Runs a connector (configured in Settings → Connectors) — dispatched for real in a
                live call (fire-and-forget; the flow always continues below regardless of outcome).
                The simulator only dry-runs this step (shows the rendered payload in its trace,
                never actually sends) so testing a flow never risks a real SMS/email/webhook.
              </div>
              <ActionConfigFields action={node.action} onChange={(action) => onUpdateNode({ ...node, action })} />
              <div className="space-y-1.5">
                <Label>Then go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={currentTarget} onChange={(t) => onSetTarget(node.id, t)} />
              </div>
            </>
          )}

          {node.kind === "transfer" && (
            <>
              <div className="rounded-lg border border-dashed bg-muted/30 p-2.5 text-xs text-muted-foreground">
                Live call transfer needs telephony (Phase 4) — until then this node announces the
                transfer in text/voice and moves on.
              </div>
              <div className="space-y-1.5">
                <Label>Transfer number</Label>
                <Input
                  placeholder="+91…"
                  value={node.number}
                  onChange={(e) => onUpdateNode({ ...node, number: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Then go to</Label>
                <NextNodeSelect flow={flow} fromId={node.id} value={currentTarget} onChange={(t) => onSetTarget(node.id, t)} />
              </div>
            </>
          )}

          {node.kind === "end" && (
            <>
              <div className="space-y-1.5">
                <Label>Closing message</Label>
                <Textarea
                  rows={3}
                  value={node.closing}
                  onChange={(e) => onUpdateNode({ ...node, closing: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Outcome tag</Label>
                <Input
                  placeholder="completed"
                  value={node.outcome_tag}
                  onChange={(e) => onUpdateNode({ ...node, outcome_tag: e.target.value })}
                />
              </div>
            </>
          )}

          {node.kind !== "start" && (
            <div className="border-t pt-3">
              <Tooltip>
                <TooltipTrigger render={<span />}>
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    className="w-full"
                    onClick={() => onDelete(node.id)}
                  >
                    <Trash2 data-icon="inline-start" /> Delete node
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Any branch/edge pointing here will need retargeting.</TooltipContent>
              </Tooltip>
            </div>
          )}
        </fieldset>
      </SheetContent>
    </Sheet>
  );
}

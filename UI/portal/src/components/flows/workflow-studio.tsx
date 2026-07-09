"use client";

import { Download, FlaskConical, Settings2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useNewDraftCallFlow, usePublishCallFlow, useUpdateCallFlow, useValidateCallFlow } from "@/hooks/use-call-flows";
import {
  autoLayout,
  blankActionNode,
  blankConversationNode,
  blankDecisionNode,
  blankEndNode,
  blankKnowledgeNode,
  blankLookupNode,
  blankTransferNode,
  computeDisplayEdges,
  generateNodeId,
  needsAutoLayout,
  setNodeTarget,
} from "@/lib/flow-defaults";
import { cn } from "@/lib/utils";
import type { CallFlow, FlowNode, FlowValidationIssue, FlowVariable, WorkflowFlowJson } from "@/types/api";

import { FlowCanvas } from "./flow-canvas";
import { FlowSettingsDialog } from "./flow-settings-dialog";
import { NODE_KIND_META } from "./node-visuals";
import { NodePanel } from "./node-panel";
import { SimulatorDrawer } from "./simulator-drawer";
import { ValidationRail } from "./validation-rail";

function withLayout(fj: WorkflowFlowJson): WorkflowFlowJson {
  if (!needsAutoLayout(fj)) return fj;
  const positions = autoLayout(fj);
  return { ...fj, nodes: fj.nodes.map((n) => ({ ...n, position: positions.get(n.id) ?? n.position })) };
}

const PALETTE_KINDS: FlowNode["kind"][] = [
  "conversation",
  "decision",
  "knowledge",
  "lookup",
  "action",
  "transfer",
  "end",
];

export function WorkflowStudio({ flow }: { flow: CallFlow }) {
  const updateMutation = useUpdateCallFlow();
  const publishMutation = usePublishCallFlow();
  const newDraftMutation = useNewDraftCallFlow();
  const validateMutation = useValidateCallFlow();

  const [workingFlow, setWorkingFlow] = useState<WorkflowFlowJson>(() =>
    withLayout(flow.flow_json as WorkflowFlowJson),
  );
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [simulatorOpen, setSimulatorOpen] = useState(false);
  const [highlightedNodeId, setHighlightedNodeId] = useState<string | null>(null);
  const [issues, setIssues] = useState<FlowValidationIssue[]>([]);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">("idle");
  const dirtyRef = useRef(false);

  const isPublished = flow.status === "published";
  const selectedNode = workingFlow.nodes.find((n) => n.id === selectedNodeId) ?? null;
  const issueNodeIds = new Set(issues.map((i) => i.node_id).filter((x): x is string => !!x));

  // Live validation on debounce — every edit re-checks, publish stays
  // disabled until the list is empty.
  useEffect(() => {
    const t = setTimeout(async () => {
      try {
        const result = await validateMutation.mutateAsync(workingFlow);
        setIssues(result.issues);
      } catch {
        // network hiccup — stale issues are better than crashing the editor
      }
    }, 500);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workingFlow]);

  // Autosave draft on debounce.
  useEffect(() => {
    if (!dirtyRef.current || isPublished) return;
    setSaveState("saving");
    const t = setTimeout(async () => {
      try {
        await updateMutation.mutateAsync({ id: flow.id, body: { name: flow.name, flow_json: workingFlow } });
        setSaveState("saved");
        dirtyRef.current = false;
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Failed to save draft");
        setSaveState("idle");
      }
    }, 1000);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workingFlow]);

  function mutate(updater: (f: WorkflowFlowJson) => WorkflowFlowJson) {
    if (isPublished) return;
    setWorkingFlow(updater);
    dirtyRef.current = true;
  }

  function addNode(kind: FlowNode["kind"]) {
    const existing = new Set(workingFlow.nodes.map((n) => n.id));
    const id = generateNodeId(kind, existing);
    const fallbackTarget = workingFlow.nodes.find((n) => n.kind === "end")?.id ?? "";
    const position = { x: 300 + Math.random() * 60, y: 200 + workingFlow.nodes.length * 40 };

    let node: FlowNode;
    switch (kind) {
      case "conversation":
        node = blankConversationNode(id, position);
        break;
      case "decision":
        node = blankDecisionNode(id, position, fallbackTarget);
        break;
      case "knowledge":
        node = blankKnowledgeNode(id, position, fallbackTarget);
        break;
      case "action":
        node = blankActionNode(id, position, fallbackTarget);
        break;
      case "lookup":
        node = blankLookupNode(id, position, fallbackTarget);
        break;
      case "transfer":
        node = blankTransferNode(id, position, fallbackTarget);
        break;
      case "end":
        node = blankEndNode(id, position);
        break;
      default:
        return;
    }
    mutate((f) => ({ ...f, nodes: [...f.nodes, node] }));
    setSelectedNodeId(id);
  }

  function updateNode(updated: FlowNode) {
    mutate((f) => ({ ...f, nodes: f.nodes.map((n) => (n.id === updated.id ? updated : n)) }));
  }

  // Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5c):
  // "attach a form" copies its field defs into this flow's own `variables`
  // (skipping any name already declared — an existing per-flow customization
  // always wins) and adds them to the node's `collect` list. No new schema
  // concept travels past this point — the engine only ever sees ordinary
  // FlowVariables, exactly as it always has.
  function attachForm(nodeId: string, fields: FlowVariable[]) {
    mutate((f) => {
      const existingNames = new Set(f.variables.map((v) => v.name));
      const newVars = fields.filter((field) => field.name && !existingNames.has(field.name));
      const fieldNames = fields.map((field) => field.name).filter(Boolean);
      return {
        ...f,
        variables: [...f.variables, ...newVars],
        nodes: f.nodes.map((n) => {
          if (n.id !== nodeId || n.kind !== "conversation") return n;
          return { ...n, collect: Array.from(new Set([...n.collect, ...fieldNames])) };
        }),
      };
    });
  }

  function setTarget(nodeId: string, target: string) {
    mutate((f) => setNodeTarget(f, nodeId, target));
  }

  function deleteNode(nodeId: string) {
    mutate((f) => ({
      ...f,
      nodes: f.nodes.filter((n) => n.id !== nodeId),
      edges: f.edges.filter((e) => e.from !== nodeId && e.to !== nodeId),
    }));
    setSelectedNodeId(null);
  }

  function updatePositions(nodes: FlowNode[]) {
    mutate((f) => ({ ...f, nodes }));
  }

  async function handlePublish() {
    try {
      await publishMutation.mutateAsync(flow.id);
      toast.success("Published — endpoints on this lineage now use this version");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to publish");
    }
  }

  async function handleNewDraft() {
    try {
      const draft = await newDraftMutation.mutateAsync(flow.id);
      toast.success(`Created draft v${draft.version}`);
      window.location.href = `/flows/${draft.id}`;
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create new version");
    }
  }

  return (
    <div className="flex h-[calc(100vh-9rem)] min-h-[520px] flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h1 className="text-lg font-semibold tracking-tight">{flow.name}</h1>
          <Badge variant={isPublished ? "default" : "outline"}>
            v{flow.version} · {flow.status}
          </Badge>
          {!isPublished && (
            <span className="text-xs text-muted-foreground">
              {saveState === "saving" ? "Saving…" : saveState === "saved" ? "Saved ✓" : ""}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setSettingsOpen(true)}>
            <Settings2 data-icon="inline-start" /> Settings
          </Button>
          <Button variant="outline" size="sm" onClick={() => setSimulatorOpen(true)}>
            <FlaskConical data-icon="inline-start" /> Test in text
          </Button>
          <Button
            variant="outline"
            size="sm"
            nativeButton={false}
            render={<a href={`/api/backend/call-flows/${flow.id}/captures/export.csv`} download />}
          >
            <Download data-icon="inline-start" /> Export captures
          </Button>
          {isPublished ? (
            <Button size="sm" onClick={handleNewDraft} disabled={newDraftMutation.isPending}>
              Create new version
            </Button>
          ) : (
            <Button size="sm" onClick={handlePublish} disabled={publishMutation.isPending || issues.length > 0}>
              Publish
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-1 gap-3 overflow-hidden">
        <div className="flex w-44 shrink-0 flex-col gap-1 overflow-y-auto rounded-2xl border bg-card p-2">
          <span className="px-1.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Add step
          </span>
          {PALETTE_KINDS.map((kind) => {
            const meta = NODE_KIND_META[kind];
            const Icon = meta.icon;
            return (
              <button
                key={kind}
                type="button"
                disabled={isPublished}
                onClick={() => addNode(kind)}
                className="flex items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left text-xs font-medium transition-colors hover:bg-muted disabled:pointer-events-none disabled:opacity-50"
              >
                <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-md", meta.bg)}>
                  <Icon className={cn("size-3.5", meta.color)} />
                </span>
                {meta.label}
              </button>
            );
          })}
        </div>

        <div className="relative min-w-0 flex-1 overflow-hidden rounded-2xl border">
          <FlowCanvas
            nodes={workingFlow.nodes}
            edges={computeDisplayEdges(workingFlow)}
            selectedNodeId={selectedNodeId}
            highlightedNodeId={highlightedNodeId}
            issueNodeIds={issueNodeIds}
            onNodesChange={updatePositions}
            onNodeClick={setSelectedNodeId}
            onPaneClick={() => setSelectedNodeId(null)}
          />
        </div>
      </div>

      <ValidationRail issues={issues} onSelectNode={setSelectedNodeId} />

      <NodePanel
        open={selectedNode !== null}
        flow={workingFlow}
        node={selectedNode}
        readOnly={isPublished}
        onOpenChange={(v) => !v && setSelectedNodeId(null)}
        onUpdateNode={updateNode}
        onSetTarget={setTarget}
        onDelete={deleteNode}
        onAttachForm={attachForm}
      />

      <FlowSettingsDialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        settings={workingFlow.settings}
        variables={workingFlow.variables}
        onSave={(settings, variables) => mutate((f) => ({ ...f, settings, variables }))}
      />

      <SimulatorDrawer
        open={simulatorOpen}
        onOpenChange={setSimulatorOpen}
        callFlowId={flow.id}
        onNodeChange={setHighlightedNodeId}
      />
    </div>
  );
}

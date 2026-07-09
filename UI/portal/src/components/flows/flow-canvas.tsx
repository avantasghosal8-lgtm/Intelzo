"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { useMemo } from "react";

import { cn } from "@/lib/utils";
import type { FlowNode } from "@/types/api";

import { NODE_KIND_META, nodePreview } from "./node-visuals";

type StudioNodeData = { node: FlowNode; highlighted: boolean; hasIssue: boolean };
type StudioNode = Node<StudioNodeData & Record<string, unknown>, "studio">;

function StudioNodeCard({ data, selected }: NodeProps<StudioNode>) {
  const { node, highlighted, hasIssue } = data;
  const meta = NODE_KIND_META[node.kind];
  const Icon = meta.icon;
  const showTargetHandle = node.kind !== "start";
  const showSourceHandle = node.kind !== "end";

  return (
    <div
      className={cn(
        "w-56 rounded-xl border bg-card p-3 shadow-sm transition-shadow hover:shadow-md",
        selected && "ring-2 ring-primary",
        highlighted && "ring-2 ring-success",
        hasIssue && !selected && !highlighted && "border-destructive/50",
      )}
    >
      {showTargetHandle && <Handle type="target" position={Position.Top} className="!bg-muted-foreground" />}
      <div className="flex items-center gap-2">
        <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-md", meta.bg)}>
          <Icon className={cn("size-3.5", meta.color)} />
        </span>
        <span className="min-w-0 flex-1 truncate text-[12px] font-semibold">{node.id}</span>
        {hasIssue && <span className="size-1.5 shrink-0 rounded-full bg-destructive" />}
      </div>
      <p className="mt-1.5 line-clamp-2 text-[11px] leading-snug text-muted-foreground">
        {nodePreview(node)}
      </p>
      {showSourceHandle && <Handle type="source" position={Position.Bottom} className="!bg-muted-foreground" />}
    </div>
  );
}

const nodeTypes: NodeTypes = { studio: StudioNodeCard as unknown as NodeTypes[string] };

export function FlowCanvas({
  nodes,
  edges,
  selectedNodeId,
  highlightedNodeId,
  issueNodeIds,
  onNodesChange,
  onNodeClick,
  onPaneClick,
}: {
  nodes: FlowNode[];
  edges: { id: string; source: string; target: string; label?: string }[];
  selectedNodeId: string | null;
  highlightedNodeId: string | null;
  issueNodeIds: Set<string>;
  onNodesChange: (updated: FlowNode[]) => void;
  onNodeClick: (nodeId: string) => void;
  onPaneClick: () => void;
}) {
  const rfNodes: StudioNode[] = useMemo(
    () =>
      nodes.map((n) => ({
        id: n.id,
        type: "studio",
        position: n.position,
        selected: n.id === selectedNodeId,
        data: { node: n, highlighted: n.id === highlightedNodeId, hasIssue: issueNodeIds.has(n.id) },
      })),
    [nodes, selectedNodeId, highlightedNodeId, issueNodeIds],
  );

  const rfEdges: Edge[] = useMemo(
    () =>
      edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label,
        animated: e.target === highlightedNodeId,
        style: { stroke: "var(--muted-foreground)" },
        labelStyle: { fontSize: 10, fill: "var(--muted-foreground)" },
      })),
    [edges, highlightedNodeId],
  );

  return (
    <ReactFlowProvider>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        nodeTypes={nodeTypes}
        onNodesChange={(changes) => {
          // Only position/drag changes are ever applied back — node
          // add/remove/data edits go through the Studio's own toolbar/panel,
          // not React Flow's generic change stream.
          let next = nodes;
          let mutated = false;
          for (const change of changes) {
            if (change.type === "position" && change.position) {
              next = next.map((n) => (n.id === change.id ? { ...n, position: change.position! } : n));
              mutated = true;
            }
          }
          if (mutated) onNodesChange(next);
        }}
        onNodeClick={(_e, node) => onNodeClick(node.id)}
        onPaneClick={onPaneClick}
        fitView
        proOptions={{ hideAttribution: true }}
        className="bg-muted/20"
      >
        <Background gap={20} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </ReactFlowProvider>
  );
}

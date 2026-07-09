"use client";

import { CircleCheck, TriangleAlert } from "lucide-react";

import type { FlowValidationIssue } from "@/types/api";

export function ValidationRail({
  issues,
  onSelectNode,
}: {
  issues: FlowValidationIssue[];
  onSelectNode: (nodeId: string) => void;
}) {
  if (issues.length === 0) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-success/30 bg-success/5 px-3 py-2 text-xs text-success">
        <CircleCheck className="size-3.5 shrink-0" />
        No issues — this flow is ready to publish.
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-1.5 text-xs font-medium text-destructive">
        <TriangleAlert className="size-3.5" />
        {issues.length} issue{issues.length === 1 ? "" : "s"} to fix before publishing
      </div>
      <div className="max-h-40 space-y-1 overflow-y-auto">
        {issues.map((issue, i) => (
          <button
            key={i}
            type="button"
            disabled={!issue.node_id}
            onClick={() => issue.node_id && onSelectNode(issue.node_id)}
            className="block w-full rounded-md border border-destructive/20 bg-destructive/5 px-2.5 py-1.5 text-left text-xs text-destructive/90 transition-colors enabled:hover:bg-destructive/10 disabled:cursor-default"
          >
            {issue.node_id && <span className="font-mono font-medium">{issue.node_id}: </span>}
            {issue.message}
          </button>
        ))}
      </div>
    </div>
  );
}

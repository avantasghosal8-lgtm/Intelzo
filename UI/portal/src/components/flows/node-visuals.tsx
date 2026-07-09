import {
  CircleDot,
  Flag,
  type LucideIcon,
  MessageCircle,
  Phone,
  Radar,
  Sparkles,
  Split,
  Zap,
} from "lucide-react";

import type { FlowNode } from "@/types/api";

// Fixed-order categorical palette, one hue per node kind — distinct from
// each other AND from the brand accent (which now occupies the teal slot
// `transfer` used to sit in, and which `conversation` used to alias via
// `--info === --primary`). `start`/`end` stay brand/neutral since they're
// not really "one of the seven kinds" so much as the flow's fixed bookends.
export const NODE_KIND_META: Record<
  FlowNode["kind"],
  { label: string; icon: LucideIcon; color: string; bg: string }
> = {
  start: { label: "Start", icon: Flag, color: "text-primary", bg: "bg-primary/10" },
  conversation: { label: "Conversation", icon: MessageCircle, color: "text-blue-500", bg: "bg-blue-500/10" },
  decision: { label: "Decision", icon: Split, color: "text-warning", bg: "bg-warning/10" },
  knowledge: { label: "Knowledge", icon: Sparkles, color: "text-purple-500", bg: "bg-purple-500/10" },
  action: { label: "Action", icon: Zap, color: "text-rose-500", bg: "bg-rose-500/10" },
  lookup: { label: "Lookup", icon: Radar, color: "text-cyan-500", bg: "bg-cyan-500/10" },
  transfer: { label: "Transfer", icon: Phone, color: "text-indigo-500", bg: "bg-indigo-500/10" },
  end: { label: "End", icon: CircleDot, color: "text-muted-foreground", bg: "bg-muted" },
};

export function nodePreview(node: FlowNode): string {
  switch (node.kind) {
    case "start":
      return node.greeting;
    case "conversation":
      return node.objective;
    case "decision":
      return `${node.branches.length} branch${node.branches.length === 1 ? "" : "es"}`;
    case "knowledge":
      return "Searches the knowledge base for grounding";
    case "action":
      return "Runs a connector action";
    case "lookup":
      return node.connector_id ? "Real-time API lookup" : "Real-time API lookup (no connector set)";
    case "transfer":
      return node.number ? `Transfer to ${node.number}` : "Transfer (no number set)";
    case "end":
      return node.closing;
  }
}

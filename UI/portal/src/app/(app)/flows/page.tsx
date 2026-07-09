"use client";

import { Cable, MessageSquareText, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { TemplateGalleryDialog } from "@/components/flows/template-gallery-dialog";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCallFlows, useCreateCallFlow } from "@/hooks/use-call-flows";
import { useTelephonyEndpoints } from "@/hooks/use-telephony-endpoints";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CallFlow, FlowJson } from "@/types/api";

const STATUS_STYLE: Record<string, string> = {
  published: "text-success",
  draft: "text-muted-foreground",
  archived: "text-muted-foreground",
};

function flowPreview(flow: CallFlow): string {
  if (flow.flow_json.type === "prompt") return flow.flow_json.greeting || "No greeting set";
  const start = flow.flow_json.nodes.find((n) => n.kind === "start");
  return start?.greeting || "No greeting set";
}

function FlowTypeIcon({ flow }: { flow: CallFlow }) {
  return flow.flow_json.type === "workflow" ? (
    <Workflow className="size-4 text-primary" />
  ) : (
    <MessageSquareText className="size-4 text-primary" />
  );
}

export default function FlowsPage() {
  const router = useRouter();
  const { data, isLoading } = useCallFlows();
  const { data: endpoints } = useTelephonyEndpoints();
  const createMutation = useCreateCallFlow();
  const [galleryOpen, setGalleryOpen] = useState(false);

  async function handleChooseTemplate(name: string, flow_json: FlowJson) {
    const flow = await createMutation.mutateAsync({ name, flow_json });
    setGalleryOpen(false);
    router.push(`/flows/${flow.id}`);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Flows"
        description="Conversation instructions your agent follows on each call."
        actions={
          <Button onClick={() => setGalleryOpen(true)} disabled={createMutation.isPending}>
            New flow
          </Button>
        }
      />

      {isLoading || !data ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-36 w-full" />
          ))}
        </div>
      ) : data.length === 0 ? (
        <EmptyState
          icon={Workflow}
          title="No flows yet"
          description="A flow is your agent's greeting and instructions for a call. Create one to get started."
          action={
            <Button size="sm" onClick={() => setGalleryOpen(true)} disabled={createMutation.isPending}>
              New flow
            </Button>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((flow) => {
            const assignedCount = endpoints?.filter((ep) => ep.call_flow_id === flow.id).length ?? 0;
            return (
              <Link
                key={flow.id}
                href={`/flows/${flow.id}`}
                className="group flex flex-col rounded-xl border bg-card p-4 outline-none transition-all hover:border-ring/40 hover:shadow-sm focus-visible:ring-2 focus-visible:ring-ring"
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
                    <FlowTypeIcon flow={flow} />
                  </span>
                  <span
                    className={cn(
                      "inline-flex items-center gap-1.5 text-[11px] font-medium",
                      STATUS_STYLE[flow.status],
                    )}
                  >
                    <span
                      className={cn(
                        "size-1.5 rounded-full",
                        flow.status === "published" ? "bg-success" : "bg-muted-foreground",
                      )}
                    />
                    {flow.status}
                  </span>
                </div>

                <h3 className="mt-3 truncate text-[14px] font-semibold group-hover:text-primary">
                  {flow.name}
                </h3>
                <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{flowPreview(flow)}</p>

                <div className="mt-auto flex items-center justify-between gap-2 pt-4 text-xs text-muted-foreground">
                  <span>v{flow.version} · updated {formatRelative(flow.updated_at)}</span>
                  <div className="flex items-center gap-1">
                    {flow.flow_json.type === "workflow" && (
                      <Badge variant="outline" className="text-[10px]">
                        {flow.flow_json.nodes.length} steps
                      </Badge>
                    )}
                    {assignedCount > 0 && (
                      <Badge variant="secondary" className="gap-1 text-[10px]">
                        <Cable className="size-3" /> {assignedCount}
                      </Badge>
                    )}
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      <TemplateGalleryDialog
        open={galleryOpen}
        onOpenChange={setGalleryOpen}
        onChoose={handleChooseTemplate}
      />
    </div>
  );
}

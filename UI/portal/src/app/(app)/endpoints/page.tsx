"use client";

import { Cable, Code2, Lock, Pencil, Phone, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmbedSnippet } from "@/components/endpoints/embed-snippet";
import { EndpointFormDialog } from "@/components/endpoints/endpoint-form-dialog";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useCallFlows } from "@/hooks/use-call-flows";
import {
  useCreateEndpoint,
  useDeleteEndpoint,
  useTelephonyEndpoints,
  useUpdateEndpoint,
} from "@/hooks/use-telephony-endpoints";
import { useVoiceConfigs } from "@/hooks/use-voice-configs";
import { cn } from "@/lib/utils";
import type { TelephonyEndpoint } from "@/types/api";

const KIND_LABEL: Record<string, string> = {
  web_embed: "Web embed",
  pstn_did: "Phone number",
  sip_uri: "SIP",
};

interface EndpointFormState {
  kind: string;
  voice_config_id: string;
  call_flow_id: string;
  direction: string;
}

function EndpointCard({
  endpoint,
  voiceConfigs,
  callFlows,
  onUpdate,
  onDelete,
}: {
  endpoint: TelephonyEndpoint;
  voiceConfigs: { id: string; name: string }[];
  callFlows: { id: string; name: string; version: number; status: string }[];
  onUpdate: (body: EndpointFormState) => Promise<unknown>;
  onDelete: () => Promise<unknown>;
}) {
  const [showSnippet, setShowSnippet] = useState(false);
  const voiceConfigName =
    voiceConfigs.find((v) => v.id === endpoint.voice_config_id)?.name ?? "Unknown config";
  const flow = callFlows.find((f) => f.id === endpoint.call_flow_id);
  const active = endpoint.status === "active";

  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
            <Cable className="size-4 text-primary" />
          </span>
          <div>
            <div className="font-mono text-[13px] font-medium">{endpoint.address}</div>
            <div className="text-xs text-muted-foreground">{KIND_LABEL[endpoint.kind] ?? endpoint.kind}</div>
          </div>
        </div>
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border bg-background px-2 py-0.5 text-[11px] font-medium",
            active ? "text-success" : "text-muted-foreground",
          )}
        >
          <span className={cn("size-1.5 rounded-full", active ? "bg-success" : "bg-muted-foreground")} />
          {endpoint.status}
        </span>
      </div>

      <div className="mt-3 space-y-1 border-t pt-3 text-xs">
        <div className="flex justify-between gap-2">
          <span className="text-muted-foreground">Voice config</span>
          <span className="truncate font-medium">{voiceConfigName}</span>
        </div>
        <div className="flex justify-between gap-2">
          <span className="text-muted-foreground">Call flow</span>
          <span className="truncate font-medium">
            {flow ? `${flow.name} (v${flow.version})` : "Unknown flow"}
          </span>
        </div>
        <div className="flex justify-between gap-2">
          <span className="text-muted-foreground">Direction</span>
          <span className="font-medium capitalize">{endpoint.direction}</span>
        </div>
      </div>

      <div className="mt-3 flex items-center gap-2">
        {endpoint.kind === "web_embed" && (
          <Button
            size="sm"
            variant="outline"
            className="flex-1"
            onClick={() => setShowSnippet((v) => !v)}
          >
            <Code2 data-icon="inline-start" /> {showSnippet ? "Hide snippet" : "Embed snippet"}
          </Button>
        )}
        <EndpointFormDialog
          existing={endpoint}
          voiceConfigs={voiceConfigs as never}
          callFlows={callFlows as never}
          onSubmit={onUpdate}
          trigger={
            <Button size="icon-sm" variant="outline" aria-label="Edit endpoint">
              <Pencil />
            </Button>
          }
        />
        <ConfirmDialog
          trigger={
            <Button size="icon-sm" variant="outline" aria-label="Delete endpoint">
              <Trash2 />
            </Button>
          }
          title="Delete this endpoint?"
          description={`"${endpoint.address}" will stop accepting connections immediately.`}
          confirmLabel="Delete"
          onConfirm={async () => {
            try {
              await onDelete();
            } catch (err) {
              toast.error(err instanceof Error ? err.message : "Failed to delete");
              throw err;
            }
          }}
        />
      </div>

      {showSnippet && (
        <div className="mt-3">
          <EmbedSnippet address={endpoint.address} />
        </div>
      )}
    </div>
  );
}

function ComingSoonCard({ label, description }: { label: string; description: string }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <div className="flex cursor-not-allowed flex-col items-start gap-2.5 rounded-xl border border-dashed p-4 opacity-60" />
        }
      >
        <span className="flex size-9 items-center justify-center rounded-lg bg-muted">
          <Phone className="size-4 text-muted-foreground" />
        </span>
        <div>
          <div className="flex items-center gap-1.5 text-[13px] font-medium">
            {label} <Lock className="size-3 text-muted-foreground" />
          </div>
          <div className="text-xs text-muted-foreground">{description}</div>
        </div>
      </TooltipTrigger>
      <TooltipContent>Available once telephony (Phase 4) ships</TooltipContent>
    </Tooltip>
  );
}

export default function EndpointsPage() {
  const { data: endpoints, isLoading } = useTelephonyEndpoints();
  const { data: voiceConfigs } = useVoiceConfigs();
  const { data: callFlows } = useCallFlows();
  const createMutation = useCreateEndpoint();
  const updateMutation = useUpdateEndpoint();
  const deleteMutation = useDeleteEndpoint();

  const loading = isLoading || !endpoints || !voiceConfigs || !callFlows;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Endpoints"
        description="Where callers reach your agent — embed widgets and phone numbers."
        actions={
          voiceConfigs && callFlows ? (
            <EndpointFormDialog
              voiceConfigs={voiceConfigs}
              callFlows={callFlows}
              onSubmit={(body) => createMutation.mutateAsync(body)}
              trigger={<Button>New endpoint</Button>}
            />
          ) : undefined
        }
      />

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-48 w-full" />
          ))}
        </div>
      ) : endpoints.length === 0 && voiceConfigs.length > 0 && callFlows.length > 0 ? (
        <EmptyState
          icon={Cable}
          title="No endpoints yet"
          description="Create a web-embed endpoint to get an install snippet for your site."
          action={
            <EndpointFormDialog
              voiceConfigs={voiceConfigs}
              callFlows={callFlows}
              onSubmit={(body) => createMutation.mutateAsync(body)}
              trigger={<Button size="sm">New endpoint</Button>}
            />
          }
        />
      ) : endpoints.length === 0 ? (
        <EmptyState
          icon={Cable}
          title="Set up a voice config and flow first"
          description="Endpoints need a voice config and a call flow to attach to — create those on Voice Settings and Flows first."
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {endpoints.map((ep) => (
            <EndpointCard
              key={ep.id}
              endpoint={ep}
              voiceConfigs={voiceConfigs}
              callFlows={callFlows}
              onUpdate={(body) => updateMutation.mutateAsync({ id: ep.id, body })}
              onDelete={() => deleteMutation.mutateAsync(ep.id)}
            />
          ))}
          <ComingSoonCard label="SIP URI" description="Bring your own SIP trunk" />
        </div>
      )}
    </div>
  );
}

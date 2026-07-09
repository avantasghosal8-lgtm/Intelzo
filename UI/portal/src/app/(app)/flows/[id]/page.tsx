"use client";

import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { WorkflowStudio } from "@/components/flows/workflow-studio";
import {
  useCallFlow,
  useNewDraftCallFlow,
  usePublishCallFlow,
  useUpdateCallFlow,
} from "@/hooks/use-call-flows";
import { ApiError } from "@/lib/api-client";
import type { CallFlow, PromptFlowJson } from "@/types/api";

type ToolWebhook = NonNullable<PromptFlowJson["tools"]>[number];

function PromptFlowEditor({ flow }: { flow: CallFlow }) {
  const router = useRouter();
  const updateMutation = useUpdateCallFlow();
  const publishMutation = usePublishCallFlow();
  const newDraftMutation = useNewDraftCallFlow();
  const promptFlow = flow.flow_json as PromptFlowJson;

  const [name, setName] = useState(flow.name);
  const [systemPrompt, setSystemPrompt] = useState(promptFlow.system_prompt);
  const [greeting, setGreeting] = useState(promptFlow.greeting);
  const [tools, setTools] = useState<ToolWebhook[]>(promptFlow.tools ?? []);
  const [handoffNumber, setHandoffNumber] = useState(promptFlow.handoff?.number ?? "");

  useEffect(() => {
    setName(flow.name);
    setSystemPrompt(promptFlow.system_prompt);
    setGreeting(promptFlow.greeting);
    setTools(promptFlow.tools ?? []);
    setHandoffNumber(promptFlow.handoff?.number ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flow.id]);

  const isPublished = flow.status === "published";

  async function handleSave() {
    try {
      await updateMutation.mutateAsync({
        id: flow.id,
        body: {
          name,
          flow_json: {
            type: "prompt",
            system_prompt: systemPrompt,
            greeting,
            ...(tools.length > 0 ? { tools } : {}),
            ...(handoffNumber ? { handoff: { number: handoffNumber, reasons: [] } } : {}),
          },
        },
      });
      toast.success("Draft saved");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to save");
    }
  }

  async function handlePublish() {
    try {
      await publishMutation.mutateAsync(flow.id);
      toast.success("Published — endpoints on this lineage now use this version");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to publish");
    }
  }

  async function handleNewDraft() {
    try {
      const draft = await newDraftMutation.mutateAsync(flow.id);
      toast.success(`Created draft v${draft.version}`);
      router.push(`/flows/${draft.id}`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to create new version");
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{flow.name}</h1>
          <p className="mt-1 flex items-center gap-2 text-sm text-muted-foreground">
            v{flow.version}
            <Badge variant={flow.status === "published" ? "default" : "outline"}>
              {flow.status}
            </Badge>
          </p>
        </div>
        <div className="flex gap-2">
          {isPublished ? (
            <Button onClick={handleNewDraft} disabled={newDraftMutation.isPending}>
              Create new version
            </Button>
          ) : (
            <>
              <Button variant="outline" onClick={handleSave} disabled={updateMutation.isPending}>
                Save draft
              </Button>
              <Button onClick={handlePublish} disabled={publishMutation.isPending}>
                Publish
              </Button>
            </>
          )}
        </div>
      </div>

      <div className="space-y-2">
        <Label>Name</Label>
        <Input value={name} onChange={(e) => setName(e.target.value)} disabled={isPublished} />
      </div>

      <div className="space-y-2">
        <Label>System prompt</Label>
        <Textarea
          rows={5}
          value={systemPrompt}
          onChange={(e) => setSystemPrompt(e.target.value)}
          disabled={isPublished}
        />
      </div>

      <div className="space-y-2">
        <Label>Greeting</Label>
        <Textarea
          rows={2}
          value={greeting}
          onChange={(e) => setGreeting(e.target.value)}
          disabled={isPublished}
        />
      </div>

      <div className="rounded-md border border-dashed p-3 text-xs text-muted-foreground">
        Tool webhooks and the handoff number below are saved with this flow but are not yet
        consumed by the voice agent — that wiring lands in a later phase.
      </div>

      <div className="space-y-2">
        <Label>Tool webhooks</Label>
        {tools.map((tool, i) => (
          <div key={i} className="flex gap-2">
            <Input
              placeholder="name"
              value={tool.name}
              disabled={isPublished}
              onChange={(e) =>
                setTools((t) => t.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))
              }
            />
            <Input
              placeholder="https://..."
              value={tool.url}
              disabled={isPublished}
              onChange={(e) =>
                setTools((t) => t.map((x, j) => (j === i ? { ...x, url: e.target.value } : x)))
              }
            />
            {!isPublished && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setTools((t) => t.filter((_, j) => j !== i))}
              >
                Remove
              </Button>
            )}
          </div>
        ))}
        {!isPublished && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setTools((t) => [...t, { name: "", url: "" }])}
          >
            Add tool webhook
          </Button>
        )}
      </div>

      <div className="space-y-2">
        <Label>Handoff number</Label>
        <Input
          placeholder="+91..."
          value={handoffNumber}
          disabled={isPublished}
          onChange={(e) => setHandoffNumber(e.target.value)}
        />
      </div>
    </div>
  );
}

export default function FlowDetailPage() {
  const params = useParams<{ id: string }>();
  const { data: flow, isLoading } = useCallFlow(params.id);

  if (isLoading || !flow) {
    return <Skeleton className="h-96 w-full" />;
  }

  return (
    <div className="space-y-3">
      <Link
        href="/flows"
        className="inline-flex items-center gap-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ChevronLeft className="size-4" /> All flows
      </Link>
      {flow.flow_json.type === "workflow" ? (
        <WorkflowStudio flow={flow} />
      ) : (
        <PromptFlowEditor flow={flow} />
      )}
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowDownLeft,
  ArrowUpRight,
  Bot,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CircleX,
  Copy,
  Frown,
  Meh,
  MessageSquareText,
  RotateCw,
  Smile,
  Sparkles,
  User,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Fragment, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { CallStatusBadge } from "@/components/calls/call-status-badge";
import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useActionRuns, useConnectors } from "@/hooks/use-connectors";
import { useCall, useCallAnalysis, useCallCapture, useReanalyzeCall, useRecordingUrl, useTranscript } from "@/hooks/use-calls";
import { api, ApiError } from "@/lib/api-client";
import { formatDateTime, formatDuration } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { PaginatedCalls, Sentiment, TranscriptItem } from "@/types/api";

const SENTIMENT_META: Record<Sentiment, { icon: typeof Smile; color: string; bg: string; label: string }> = {
  positive: { icon: Smile, color: "text-success", bg: "bg-success/10", label: "Positive" },
  neutral: { icon: Meh, color: "text-muted-foreground", bg: "bg-muted", label: "Neutral" },
  negative: { icon: Frown, color: "text-destructive", bg: "bg-destructive/10", label: "Negative" },
};

function AnalysisCard({ callId }: { callId: string }) {
  const { data: analysis, isLoading } = useCallAnalysis(callId);
  const reanalyzeMutation = useReanalyzeCall();

  async function handleReanalyze() {
    try {
      await reanalyzeMutation.mutateAsync(callId);
      toast.success("Analysis refreshed");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to analyze");
    }
  }

  if (isLoading) return <Skeleton className="h-24 w-full" />;

  if (!analysis) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-xl border border-dashed bg-muted/30 p-4">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Sparkles className="size-4" />
          No analysis yet — needs Sarvam configured and a transcript of at least 10 seconds.
        </div>
        <Button size="sm" variant="outline" onClick={handleReanalyze} disabled={reanalyzeMutation.isPending}>
          <RotateCw data-icon="inline-start" /> Analyze now
        </Button>
      </div>
    );
  }

  const meta = SENTIMENT_META[analysis.sentiment];
  const SentimentIcon = meta.icon;

  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full", meta.bg)}>
            <SentimentIcon className={cn("size-4", meta.color)} />
          </span>
          <div>
            <p className="text-[13px] leading-relaxed">{analysis.summary}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <Badge variant="outline" className={cn("gap-1 text-[11px]", meta.color)}>
                {meta.label}
              </Badge>
              {analysis.goal_achieved !== null && (
                <Badge
                  variant="outline"
                  className={cn("gap-1 text-[11px]", analysis.goal_achieved ? "text-success" : "text-destructive")}
                  title={analysis.goal_reason ?? undefined}
                >
                  {analysis.goal_achieved ? <CircleCheck className="size-3" /> : <CircleX className="size-3" />}
                  {analysis.goal_achieved ? "Goal achieved" : "Goal not achieved"}
                </Badge>
              )}
              {analysis.tags.map((tag) => (
                <Badge key={tag} variant="secondary" className="text-[11px]">
                  {tag}
                </Badge>
              ))}
            </div>
          </div>
        </div>
        <Tooltip>
          <TooltipTrigger
            render={
              <Button
                size="icon-sm"
                variant="ghost"
                aria-label="Re-analyze"
                onClick={handleReanalyze}
                disabled={reanalyzeMutation.isPending}
              />
            }
          >
            <RotateCw className={cn(reanalyzeMutation.isPending && "animate-spin")} />
          </TooltipTrigger>
          <TooltipContent>Re-analyze this call</TooltipContent>
        </Tooltip>
      </div>
    </div>
  );
}

function ActionsSection({ callId }: { callId: string }) {
  const { data: runs, isLoading } = useActionRuns(callId);
  const { data: connectors } = useConnectors();

  if (isLoading || !runs) return <Skeleton className="h-16 w-full" />;
  if (runs.length === 0) return null;

  return (
    <div className="rounded-xl border bg-card">
      <div className="border-b px-4 py-3 text-sm font-semibold">Actions</div>
      <div className="divide-y">
        {runs.map((run) => {
          const connectorName = connectors?.find((c) => c.id === run.connector_id)?.name ?? "Unknown connector";
          return (
            <div key={run.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <div className="min-w-0">
                <div className="text-[13px] font-medium">{connectorName}</div>
                <div className="text-xs text-muted-foreground">
                  {run.trigger} · {formatDateTime(run.created_at)}
                  {run.error && <span className="text-destructive"> · {run.error}</span>}
                </div>
              </div>
              <Badge
                variant={run.status === "sent" ? "secondary" : run.status === "failed" ? "destructive" : "outline"}
                className="text-[11px]"
              >
                {run.status}
              </Badge>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
 * §6d) — the voice-filled intake form's answers, rendered against the
 * *pinned* flow version's own definitions (labels/options), not the flow's
 * current (possibly since-edited) ones. Renders nothing at all when there's
 * no capture for this call — most calls today are still prompt-type flows,
 * where this concept doesn't apply. */
function CapturedDetailsCard({ callId }: { callId: string }) {
  const { data: capture, isLoading } = useCallCapture(callId);

  if (isLoading) return <Skeleton className="h-24 w-full" />;
  if (!capture || Object.keys(capture.data).length === 0) return null;

  return (
    <div className="rounded-xl border bg-card p-4">
      <h2 className="mb-1 text-sm font-semibold">Captured details</h2>
      <div className="divide-y">
        {capture.variable_defs
          .filter((def) => capture.data[def.name] !== undefined && capture.data[def.name] !== null)
          .map((def) => {
            const value = capture.data[def.name];
            const display = Array.isArray(value) ? value.join(", ") : String(value);
            return <MetaRow key={def.name} label={def.label || def.name} value={display} />;
          })}
      </div>
    </div>
  );
}

function msOffset(ms: number | null): string {
  if (ms === null) return "";
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Adjacent call (for prev/next nav) by started_at, excluding the current one. */
function useAdjacentCall(startedAt: string | undefined, dir: "newer" | "older") {
  return useQuery({
    queryKey: ["calls", "adjacent", startedAt, dir],
    enabled: Boolean(startedAt),
    queryFn: () => {
      const ts = new Date(startedAt!).getTime();
      const params = new URLSearchParams({ page_size: "1" });
      if (dir === "newer") {
        params.set("from", new Date(ts + 1).toISOString());
        params.set("sort", "started_at");
      } else {
        params.set("to", new Date(ts - 1).toISOString());
        params.set("sort", "-started_at");
      }
      return api.get<PaginatedCalls>(`/calls?${params.toString()}`);
    },
  });
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Splits `text` on a case-insensitive match of `query` and wraps matches in
 * <mark> — the transcript-search equivalent of "narrows the table to the
 * right call" also showing *which line* matched, not just which call. */
function HighlightedText({ text, query }: { text: string; query: string }) {
  if (!query.trim()) return <>{text}</>;
  const parts = text.split(new RegExp(`(${escapeRegExp(query)})`, "gi"));
  if (parts.length === 1) return <>{text}</>;
  return (
    <>
      {parts.map((part, i) =>
        part.toLowerCase() === query.toLowerCase() ? (
          <mark key={i} className="rounded-sm bg-[var(--warning)]/40 px-0.5 text-inherit">
            {part}
          </mark>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}

function TranscriptBubbles({ items, highlightQuery }: { items: TranscriptItem[]; highlightQuery?: string }) {
  const firstMatchRef = useRef<HTMLDivElement>(null);
  const firstMatchSeq = highlightQuery
    ? items.find((item) => item.text.toLowerCase().includes(highlightQuery.toLowerCase()))?.seq
    : undefined;

  useEffect(() => {
    firstMatchRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
    // Only on mount / when the target line changes — not on every re-render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [firstMatchSeq]);

  return (
    <div className="space-y-4">
      {items.map((item) => {
        const isAgent = item.speaker === "agent";
        const isFirstMatch = item.seq === firstMatchSeq;
        return (
          <div
            key={item.seq}
            ref={isFirstMatch ? firstMatchRef : undefined}
            className={cn("flex gap-2.5", !isAgent && "flex-row-reverse")}
          >
            <span
              className={cn(
                "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full",
                isAgent ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground",
              )}
            >
              {isAgent ? <Bot className="size-3.5" /> : <User className="size-3.5" />}
            </span>
            <div className={cn("max-w-[75%]", !isAgent && "text-right")}>
              <div
                className={cn(
                  "inline-block rounded-2xl px-3.5 py-2 text-left text-sm leading-relaxed",
                  isAgent
                    ? "rounded-tl-sm bg-muted"
                    : "rounded-tr-sm bg-primary/10 dark:bg-primary/15",
                  isFirstMatch && "ring-2 ring-[var(--warning)] ring-offset-1 ring-offset-background",
                )}
              >
                {highlightQuery ? <HighlightedText text={item.text} query={highlightQuery} /> : item.text}
              </div>
              <div className="mt-1 flex items-center gap-1.5 text-[10px] text-muted-foreground">
                <span className={cn("capitalize", !isAgent && "ml-auto")}>
                  {isAgent ? "Agent" : "Caller"}
                </span>
                {item.started_ms !== null && <span>· {msOffset(item.started_ms)}</span>}
                {item.language && <span className="uppercase">· {item.language}</span>}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function RecordingBar({ callId, hasRecording }: { callId: string; hasRecording: boolean }) {
  const [requested, setRequested] = useState(false);
  const { data, error, isFetching } = useRecordingUrl(callId, requested && hasRecording);

  let content: React.ReactNode;
  if (!hasRecording) {
    content = <span className="text-xs text-muted-foreground">No recording for this call.</span>;
  } else if (!requested) {
    content = (
      <Button size="sm" variant="outline" onClick={() => setRequested(true)}>
        Load recording
      </Button>
    );
  } else if (isFetching) {
    content = <Skeleton className="h-8 w-full max-w-md" />;
  } else if (error) {
    const status = error instanceof ApiError ? error.status : null;
    content = (
      <span className="text-xs text-muted-foreground">
        {status === 501
          ? "Recording storage isn't configured for this deployment yet — the recording exists and will be playable once object storage is set up."
          : "No recording is available for this call."}
      </span>
    );
  } else if (data) {
    content = <audio controls src={data.url} className="h-9 w-full max-w-xl" />;
  }

  return (
    <div className="sticky bottom-0 -mx-4 mt-6 border-t bg-background/85 px-4 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
      <div className="flex items-center gap-3">
        <span className="text-xs font-medium text-muted-foreground">Recording</span>
        {content}
      </div>
    </div>
  );
}

function MetaRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 py-1.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-right text-[13px]">{value}</span>
    </div>
  );
}

export default function CallDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const highlightQuery = searchParams.get("hl") ?? undefined;
  const callId = params.id;

  const { data: call, isLoading: callLoading } = useCall(callId);
  const { data: transcript, isLoading: transcriptLoading } = useTranscript(callId);
  const { data: newer } = useAdjacentCall(call?.started_at, "newer");
  const { data: older } = useAdjacentCall(call?.started_at, "older");

  if (callLoading || !call) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <Skeleton className="h-96 w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      </div>
    );
  }

  const newerId = newer?.items[0]?.id;
  const olderId = older?.items[0]?.id;

  async function copyTranscript() {
    if (!transcript?.length) return;
    await navigator.clipboard.writeText(
      transcript.map((t) => `${t.speaker === "agent" ? "Agent" : "Caller"}: ${t.text}`).join("\n"),
    );
    toast.success("Transcript copied");
  }

  const timeline = [
    { label: "Started", at: call.started_at },
    ...(call.answered_at ? [{ label: "Answered", at: call.answered_at }] : []),
    ...(call.ended_at ? [{ label: "Ended", at: call.ended_at }] : []),
  ];

  return (
    <div className="space-y-5">
      <Link
        href="/calls"
        className="inline-flex items-center gap-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ChevronLeft className="size-4" /> All calls
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">
              {call.caller_id ?? "Web caller"}
            </h1>
            <CallStatusBadge status={call.status} />
          </div>
          <button
            type="button"
            onClick={async () => {
              await navigator.clipboard.writeText(call.id);
              toast.success("Call ID copied");
            }}
            className="mt-1 inline-flex items-center gap-1 font-mono text-xs text-muted-foreground transition-colors hover:text-foreground"
          >
            {call.id} <Copy className="size-3" />
          </button>
        </div>
        <div className="flex items-center gap-1.5">
          <Tooltip>
            <TooltipTrigger
              render={
                <Button
                  variant="outline"
                  size="icon-sm"
                  aria-label="Newer call"
                  disabled={!newerId}
                  onClick={() => newerId && router.push(`/calls/${newerId}`)}
                />
              }
            >
              <ChevronLeft />
            </TooltipTrigger>
            <TooltipContent>Newer call</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger
              render={
                <Button
                  variant="outline"
                  size="icon-sm"
                  aria-label="Older call"
                  disabled={!olderId}
                  onClick={() => olderId && router.push(`/calls/${olderId}`)}
                />
              }
            >
              <ChevronRight />
            </TooltipTrigger>
            <TooltipContent>Older call</TooltipContent>
          </Tooltip>
        </div>
      </div>

      <AnalysisCard callId={callId} />

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        {/* Transcript pane */}
        <div className="rounded-xl border bg-card">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Transcript</h2>
            {transcript && transcript.length > 0 && (
              <Button variant="ghost" size="sm" onClick={copyTranscript}>
                <Copy data-icon="inline-start" /> Copy
              </Button>
            )}
          </div>
          <div className="p-4">
            {transcriptLoading ? (
              <div className="space-y-3">
                {Array.from({ length: 5 }).map((_, i) => (
                  <Skeleton key={i} className={cn("h-12 w-2/3", i % 2 && "ml-auto")} />
                ))}
              </div>
            ) : transcript && transcript.length > 0 ? (
              <TranscriptBubbles items={transcript} highlightQuery={highlightQuery} />
            ) : (
              <EmptyState
                icon={MessageSquareText}
                title="No transcript recorded"
                description="This call ended before any speech was transcribed."
                className="border-none py-10"
              />
            )}
          </div>
        </div>

        {/* Meta pane */}
        <div className="space-y-4">
          <div className="rounded-xl border bg-card p-4">
            <h2 className="mb-1 text-sm font-semibold">Details</h2>
            <div className="divide-y">
              <MetaRow
                label="Direction"
                value={
                  <span className="inline-flex items-center gap-1 capitalize">
                    {call.direction === "outbound" ? (
                      <ArrowUpRight className="size-3.5 text-muted-foreground" />
                    ) : (
                      <ArrowDownLeft className="size-3.5 text-muted-foreground" />
                    )}
                    {call.direction}
                  </span>
                }
              />
              <MetaRow label="Duration" value={<span className="tabular-nums">{formatDuration(call.duration_seconds)}</span>} />
              <MetaRow label="Caller" value={<span className="font-mono text-xs">{call.caller_id ?? "—"}</span>} />
              <MetaRow label="Callee" value={<span className="font-mono text-xs">{call.callee_id ?? "—"}</span>} />
            </div>
          </div>

          <CapturedDetailsCard callId={callId} />

          <div className="rounded-xl border bg-card p-4">
            <h2 className="mb-3 text-sm font-semibold">Timeline</h2>
            <ol className="relative space-y-4 border-l pl-4">
              {timeline.map((ev) => (
                <li key={ev.label} className="relative">
                  <span className="absolute top-1.5 -left-[21.5px] size-2.5 rounded-full border-2 border-background bg-primary" />
                  <div className="text-[13px] font-medium">{ev.label}</div>
                  <div className="text-xs text-muted-foreground">{formatDateTime(ev.at)}</div>
                </li>
              ))}
            </ol>
          </div>

          {call.outcome && (
            <details className="group rounded-xl border bg-card">
              <summary className="cursor-pointer list-none px-4 py-3 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">
                Outcome
                <span className="float-right text-xs font-normal text-muted-foreground group-open:hidden">
                  show
                </span>
              </summary>
              <pre className="overflow-x-auto border-t bg-muted/40 p-4 font-mono text-xs leading-relaxed">
                {JSON.stringify(call.outcome, null, 2)}
              </pre>
            </details>
          )}

          <ActionsSection callId={callId} />
        </div>
      </div>

      <RecordingBar callId={callId} hasRecording={call.has_recording} />
    </div>
  );
}

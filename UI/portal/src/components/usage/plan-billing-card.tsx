"use client";

import { AlertTriangle, CircleAlert } from "lucide-react";

import { Progress, ProgressIndicator, ProgressTrack } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { usePlanUsage } from "@/hooks/use-plan";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

function MetricRow({
  label,
  used,
  unit,
  pct,
  hardLimitPct,
  softLimitPct,
}: {
  label: string;
  used: number;
  unit: string;
  pct: number | null;
  hardLimitPct: number;
  softLimitPct: number;
}) {
  const clamped = pct === null ? 0 : Math.min(100, pct);
  const tone = pct === null ? "default" : pct >= hardLimitPct ? "critical" : pct >= softLimitPct ? "warning" : "default";

  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between text-sm">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums">
          {formatNumber(Math.round(used))} {unit}
          {pct !== null && <span className="ml-1.5 text-xs text-muted-foreground">({pct.toFixed(0)}%)</span>}
        </span>
      </div>
      <Progress value={clamped}>
        <ProgressTrack>
          <ProgressIndicator
            className={cn(
              tone === "critical" && "bg-destructive",
              tone === "warning" && "bg-[var(--warning)]",
            )}
          />
        </ProgressTrack>
      </Progress>
    </div>
  );
}

/** Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §6 task 9):
 * "plan card on /usage (usage vs included, projection, overage notice)".
 * Reads GET /plan (routers/billing.py) — the same Redis running counters
 * app/billing.py's enforcement checks — not /usage/summary's own separate
 * Postgres aggregation, so this can't show a different number than what's
 * actually gating calls. */
export function PlanBillingCard() {
  const { data, isLoading } = usePlanUsage();

  if (isLoading || !data) {
    return <Skeleton className="h-48 w-full" />;
  }

  if (!data.plan) {
    return (
      <div className="rounded-xl border bg-card p-4">
        <div className="text-sm font-medium">Plan & billing</div>
        <p className="mt-2 text-sm text-muted-foreground">
          This workspace isn't assigned to a plan yet — usage is unmetered. Contact your Intelzo account
          manager to get set up on a plan.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-sm font-medium">Plan & billing — {data.plan.name}</div>
          <p className="text-xs text-muted-foreground">
            ₹{formatNumber(data.plan.price_inr_month)}/month · {data.month}
          </p>
        </div>
        {data.projected_call_minutes_month_end !== null && (
          <div className="text-right text-xs text-muted-foreground">
            Projected month-end
            <div className="text-sm font-semibold tabular-nums text-foreground">
              {formatNumber(Math.round(data.projected_call_minutes_month_end))} min
            </div>
          </div>
        )}
      </div>

      {data.over_hard_limit && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          Over plan limit — new calls are being declined until usage resets or the plan is upgraded.
        </div>
      )}
      {!data.over_hard_limit && data.over_soft_limit && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-[var(--warning)]/30 bg-[var(--warning)]/10 px-3 py-2 text-sm text-[var(--warning)]">
          <CircleAlert className="mt-0.5 size-4 shrink-0" />
          Approaching this month's plan limit — consider upgrading before it's reached.
        </div>
      )}

      <div className="mt-4 space-y-3">
        <MetricRow
          label={`Call minutes / ${formatNumber(data.plan.included_call_minutes)} included`}
          used={data.call_minutes_used}
          unit="min"
          pct={data.call_minutes_pct}
          softLimitPct={data.soft_limit_pct}
          hardLimitPct={data.hard_limit_pct}
        />
        <MetricRow
          label={`STT seconds / ${formatNumber(data.plan.included_stt_seconds)} included`}
          used={data.stt_seconds_used}
          unit="sec"
          pct={data.stt_seconds_pct}
          softLimitPct={data.soft_limit_pct}
          hardLimitPct={data.hard_limit_pct}
        />
        <MetricRow
          label={`TTS characters / ${formatNumber(data.plan.included_tts_chars)} included`}
          used={data.tts_characters_used}
          unit="chars"
          pct={data.tts_characters_pct}
          softLimitPct={data.soft_limit_pct}
          hardLimitPct={data.hard_limit_pct}
        />
      </div>
    </div>
  );
}

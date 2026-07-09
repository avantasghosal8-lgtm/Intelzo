"use client";

import { Download } from "lucide-react";
import { useMemo, useState } from "react";

import { PlanUsageRing } from "@/components/dashboard/plan-usage-ring";
import { StatTile } from "@/components/dashboard/stat-tile";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PlanBillingCard } from "@/components/usage/plan-billing-card";
import { UsageLineChart } from "@/components/usage/usage-line-chart";
import { useUsageDaily, useUsageSummary } from "@/hooks/use-usage";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const RANGE_OPTIONS = [
  { label: "7 days", days: 7 },
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
];

export default function UsagePage() {
  const [days, setDays] = useState(30);
  // Memoized on `days` alone — computing this inline on every render made
  // `from` a new string each time (Date.now() drifts by milliseconds),
  // which changed useUsageDaily's queryKey every render and kept the query
  // perpetually re-fetching instead of ever settling into "success".
  const from = useMemo(
    () => new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString(),
    [days],
  );

  const { data: daily, isLoading: dailyLoading } = useUsageDaily(from);
  const { data: summary, isLoading: summaryLoading } = useUsageSummary();

  const points = daily?.points ?? [];
  const exportHref = useMemo(
    () => `/api/backend/usage/daily/export.csv?from=${encodeURIComponent(from)}`,
    [from],
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Usage"
        description="Calls, minutes and provider consumption over time."
        actions={
          <div className="flex items-center gap-2">
            <div className="flex items-center rounded-lg border p-0.5">
              {RANGE_OPTIONS.map((opt) => (
                <button
                  key={opt.days}
                  type="button"
                  onClick={() => setDays(opt.days)}
                  className={cn(
                    "rounded-md px-3 py-1 text-xs font-medium transition-colors",
                    days === opt.days
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <Button variant="outline" size="sm" nativeButton={false} render={<a href={exportHref} download />}>
              <Download data-icon="inline-start" /> Export CSV
            </Button>
          </div>
        }
      />

      {summaryLoading || !summary ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile label="Calls (MTD)" value={formatNumber(summary.calls_count_mtd)} />
          <StatTile
            label="Minutes (MTD)"
            value={formatNumber(Math.round(summary.call_minutes_mtd))}
          />
          <StatTile label="STT seconds (MTD)" value={formatNumber(Math.round(summary.stt_seconds_mtd))} />
          {summary.plan && summary.plan_minutes_usage_pct !== null ? (
            <StatTile
              label="Plan usage"
              value={`${Math.round(summary.plan_minutes_usage_pct)}%`}
              sub={`${summary.plan.name} · ${formatNumber(summary.plan.included_call_minutes)} min included`}
            >
              <PlanUsageRing pct={summary.plan_minutes_usage_pct} />
            </StatTile>
          ) : (
            <StatTile label="Plan usage" value="No plan" sub="Not assigned to this workspace" />
          )}
        </div>
      )}

      <PlanBillingCard />

      {dailyLoading || !daily ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-56 w-full" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-2 text-sm font-medium">Calls per day</div>
            <UsageLineChart
              data={points.map((p) => ({ date: p.date, value: p.calls_count }))}
              valueLabel="calls"
              gradientId="usage-calls"
            />
          </div>
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-2 text-sm font-medium">Minutes per day</div>
            <UsageLineChart
              data={points.map((p) => ({ date: p.date, value: p.call_minutes }))}
              valueLabel="minutes"
              formatValue={(v) => v.toFixed(1)}
              gradientId="usage-minutes"
            />
          </div>
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-2 text-sm font-medium">STT seconds per day</div>
            <UsageLineChart
              data={points.map((p) => ({ date: p.date, value: p.stt_seconds }))}
              valueLabel="seconds"
              gradientId="usage-stt"
            />
          </div>
          <div className="rounded-xl border bg-card p-4">
            <div className="mb-2 text-sm font-medium">TTS characters per day</div>
            <UsageLineChart
              data={points.map((p) => ({ date: p.date, value: p.tts_characters }))}
              valueLabel="characters"
              gradientId="usage-tts"
            />
          </div>
        </div>
      )}
    </div>
  );
}

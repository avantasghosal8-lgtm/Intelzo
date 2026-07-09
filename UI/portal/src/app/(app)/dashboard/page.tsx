import { Radio } from "lucide-react";
import Link from "next/link";

import { NeedsAttention } from "@/components/dashboard/needs-attention";
import { OnboardingChecklist, type OnboardingStep } from "@/components/dashboard/onboarding-checklist";
import { PlanUsageRing } from "@/components/dashboard/plan-usage-ring";
import { RecentCalls } from "@/components/dashboard/recent-calls";
import { StatTile } from "@/components/dashboard/stat-tile";
import { TrendHeroCard } from "@/components/dashboard/trend-hero-card";
import { PageHeader } from "@/components/page-header";
import { requireUser } from "@/lib/auth-server";
import { backendJson } from "@/lib/backend-server";
import { formatNumber } from "@/lib/format";
import { hasRole } from "@/lib/roles";
import type {
  CallFlow,
  PaginatedCalls,
  TelephonyEndpoint,
  UsageDaily,
  UsageSummary,
  VoiceConfig,
} from "@/types/api";

function dayKey(offsetDays: number): string {
  const d = new Date();
  d.setDate(d.getDate() - offsetDays);
  return d.toISOString().slice(0, 10);
}

/** Sum a metric over [from, to] days ago (inclusive) from the sparse daily series. */
function sumWindow(
  byDay: Map<string, { calls_count: number; call_minutes: number }>,
  fromAgo: number,
  toAgo: number,
  key: "calls_count" | "call_minutes",
): number {
  let total = 0;
  for (let ago = toAgo; ago <= fromAgo; ago++) {
    total += byDay.get(dayKey(ago))?.[key] ?? 0;
  }
  return total;
}

function pctChange(current: number, previous: number): number | null {
  if (previous === 0) return null;
  return ((current - previous) / previous) * 100;
}

export default async function DashboardPage() {
  const user = await requireUser();
  const isAdmin = hasRole(user.role, "admin");

  const [summary, daily, recentCalls, attentionCalls, activeCalls, voiceConfigs, flows, endpoints] =
    await Promise.all([
      backendJson<UsageSummary>("/usage/summary"),
      backendJson<UsageDaily>("/usage/daily"),
      backendJson<PaginatedCalls>("/calls?page=1&page_size=6"),
      backendJson<PaginatedCalls>("/calls?page=1&page_size=50"),
      backendJson<PaginatedCalls>("/calls?status=active&page_size=1"),
      isAdmin ? backendJson<VoiceConfig[]>("/voice-configs") : Promise.resolve(null),
      isAdmin ? backendJson<CallFlow[]>("/call-flows") : Promise.resolve(null),
      isAdmin ? backendJson<TelephonyEndpoint[]>("/telephony-endpoints") : Promise.resolve(null),
    ]);

  const byDay = new Map(daily.points.map((p) => [p.date, p]));
  const callsLast7 = sumWindow(byDay, 6, 0, "calls_count");
  const callsPrev7 = sumWindow(byDay, 13, 7, "calls_count");
  const minutesLast7 = sumWindow(byDay, 6, 0, "call_minutes");
  const minutesPrev7 = sumWindow(byDay, 13, 7, "call_minutes");

  const sparklineData = daily.points.map((p) => ({ date: p.date, value: p.calls_count }));

  const checklistSteps: OnboardingStep[] | null =
    voiceConfigs && flows && endpoints
      ? [
          {
            id: "voice",
            label: "Pick a voice",
            description: "Language, STT/TTS and voice model",
            href: "/voice-settings",
            done: voiceConfigs.length > 0,
          },
          {
            id: "flow",
            label: "Build a flow",
            description: "Greeting and conversation instructions",
            href: "/flows",
            done: flows.length > 0,
          },
          {
            id: "publish",
            label: "Publish it",
            description: "Make the flow live for callers",
            href: "/flows",
            done: flows.some((f) => f.status === "published"),
          },
          {
            id: "endpoint",
            label: "Create an endpoint",
            description: "Get your embed key for the widget",
            href: "/endpoints",
            done: endpoints.length > 0,
          },
          {
            id: "call",
            label: "Take a first call",
            description: "Test the agent or embed it on your site",
            href: "/test-agent",
            done: recentCalls.total > 0,
          },
        ]
      : null;

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Good ${greeting()}, ${user.tenant_name || "there"}`}
        description="Your voice agent's operating picture, updated in real time."
        actions={
          activeCalls.total > 0 ? (
            <span className="inline-flex items-center gap-2 rounded-full border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground shadow-sm">
              <Radio className="size-3.5 animate-pulse text-success" />
              {activeCalls.total} call{activeCalls.total === 1 ? "" : "s"} in progress
            </span>
          ) : undefined
        }
      />

      {checklistSteps && <OnboardingChecklist steps={checklistSteps} />}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <TrendHeroCard
            callsToday={summary.calls_today}
            callsDelta={pctChange(callsLast7, callsPrev7)}
            minutesMtd={summary.call_minutes_mtd}
            callsCountMtd={summary.calls_count_mtd}
            minutesDelta={pctChange(minutesLast7, minutesPrev7)}
            sparklineData={sparklineData}
          />
        </div>

        <div className="flex flex-col gap-4">
          <StatTile
            label="Success rate"
            value={
              summary.success_rate_pct !== null ? `${summary.success_rate_pct.toFixed(0)}%` : "—"
            }
            sub={summary.success_rate_pct === null ? "No completed calls yet" : "of ended calls completed"}
            tone={
              summary.success_rate_pct === null
                ? undefined
                : summary.success_rate_pct >= 80
                  ? "good"
                  : "critical"
            }
          >
            {summary.success_rate_pct !== null && (
              <PlanUsageRing pct={summary.success_rate_pct} size={56} variant="rate" />
            )}
          </StatTile>
          {summary.plan && summary.plan_minutes_usage_pct !== null ? (
            <StatTile
              label="Plan usage"
              value={`${Math.round(summary.plan_minutes_usage_pct)}%`}
              sub={`${summary.plan.name} · ${formatNumber(summary.plan.included_call_minutes)} min included`}
            >
              <PlanUsageRing pct={summary.plan_minutes_usage_pct} size={56} />
            </StatTile>
          ) : (
            <StatTile
              label="Plan usage"
              value="No plan"
              sub="Ask us to assign a plan to this workspace"
            />
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <div className="rounded-2xl border bg-card p-4">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-[15px] font-semibold">Needs attention</h2>
            <Link
              href="/calls"
              className="text-xs font-medium text-muted-foreground transition-colors hover:text-primary"
            >
              View all →
            </Link>
          </div>
          <NeedsAttention calls={attentionCalls.items} />
        </div>

        <div className="rounded-2xl border bg-card p-4">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-[15px] font-semibold">Recent calls</h2>
            <Link
              href="/calls"
              className="text-xs font-medium text-muted-foreground transition-colors hover:text-primary"
            >
              View all →
            </Link>
          </div>
          <RecentCalls calls={recentCalls.items} />
        </div>
      </div>
    </div>
  );
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "morning";
  if (hour < 17) return "afternoon";
  return "evening";
}

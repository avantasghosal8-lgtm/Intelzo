import { Minus, TrendingDown, TrendingUp } from "lucide-react";

import { cn } from "@/lib/utils";

function DeltaChip({ pct, label }: { pct: number | null; label: string }) {
  if (pct === null) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-muted px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
        <Minus className="size-3" /> {label}
      </span>
    );
  }
  const up = pct > 0;
  const flat = Math.abs(pct) < 0.5;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[11px] font-medium tabular-nums",
        flat
          ? "bg-muted text-muted-foreground"
          : up
            ? "bg-success/10 text-success"
            : "bg-destructive/10 text-destructive",
      )}
    >
      {flat ? (
        <Minus className="size-3" />
      ) : up ? (
        <TrendingUp className="size-3" />
      ) : (
        <TrendingDown className="size-3" />
      )}
      {flat ? "flat" : `${Math.abs(pct).toFixed(0)}%`} {label}
    </span>
  );
}

/** Tiny inline SVG trend line — server-renderable, no chart lib needed. */
function MiniSpark({ points }: { points: number[] }) {
  if (points.length < 2) return null;
  const w = 72;
  const h = 28;
  const max = Math.max(...points, 1);
  const min = Math.min(...points, 0);
  const range = max - min || 1;
  const step = w / (points.length - 1);
  const d = points
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(h - ((v - min) / range) * (h - 4) - 2).toFixed(1)}`)
    .join(" ");
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden className="shrink-0">
      <path d={d} fill="none" stroke="var(--chart-1)" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export function StatTile({
  label,
  value,
  sub,
  tone,
  delta,
  deltaLabel = "vs prev.",
  spark,
  children,
}: {
  label: string;
  value: React.ReactNode;
  sub?: string;
  tone?: "good" | "critical";
  /** Percent change vs the previous period; null renders a neutral chip. */
  delta?: number | null;
  deltaLabel?: string;
  spark?: number[];
  /** Extra visual (e.g. the plan-usage ring) rendered on the right. */
  children?: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border bg-card p-4 transition-shadow hover:shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-[13px] text-muted-foreground">{label}</div>
          <div
            className={cn(
              "mt-1 text-2xl font-semibold tracking-tight tabular-nums",
              tone === "good" && "text-[var(--chart-good)]",
              tone === "critical" && "text-[var(--chart-critical)]",
            )}
          >
            {value}
          </div>
        </div>
        {spark && <MiniSpark points={spark} />}
        {children}
      </div>
      <div className="mt-2 flex items-center gap-2">
        {delta !== undefined && <DeltaChip pct={delta} label={deltaLabel} />}
        {sub && <span className="truncate text-xs text-muted-foreground">{sub}</span>}
      </div>
    </div>
  );
}

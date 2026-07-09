import Link from "next/link";
import { Minus, TrendingDown, TrendingUp } from "lucide-react";

import { NumberTicker } from "@/components/number-ticker";
import { Sparkline } from "@/components/dashboard/sparkline";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

function Delta({ pct }: { pct: number | null }) {
  if (pct === null) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
        <Minus className="size-3" /> vs prev. 7d
      </span>
    );
  }
  const up = pct > 0;
  const flat = Math.abs(pct) < 0.5;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-[11px] font-medium tabular-nums",
        flat ? "text-muted-foreground" : up ? "text-success" : "text-destructive",
      )}
    >
      {flat ? <Minus className="size-3" /> : up ? <TrendingUp className="size-3" /> : <TrendingDown className="size-3" />}
      {flat ? "flat" : `${Math.abs(pct).toFixed(0)}%`} vs prev. 7d
    </span>
  );
}

/** The dashboard's hero: the two headline volume numbers and the trend that
 * explains them, in one card — replacing four disconnected boxes (two stat
 * tiles + a separate chart panel) with a single story. */
export function TrendHeroCard({
  callsToday,
  callsDelta,
  minutesMtd,
  callsCountMtd,
  minutesDelta,
  sparklineData,
}: {
  callsToday: number;
  callsDelta: number | null;
  minutesMtd: number;
  callsCountMtd: number;
  minutesDelta: number | null;
  sparklineData: { date: string; value: number }[];
}) {
  return (
    <div className="flex h-full flex-col rounded-2xl border bg-card p-5 transition-shadow hover:shadow-md">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex gap-8">
          <div>
            <div className="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">
              Calls today
            </div>
            <div className="mt-1 text-[28px] leading-none font-semibold tracking-tight tabular-nums">
              <NumberTicker value={callsToday} format="indian" />
            </div>
            <div className="mt-1.5">
              <Delta pct={callsDelta} />
            </div>
          </div>
          <div>
            <div className="text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">
              Minutes, MTD
            </div>
            <div className="mt-1 text-[28px] leading-none font-semibold tracking-tight tabular-nums">
              <NumberTicker value={Math.round(minutesMtd)} format="indian" />
            </div>
            <div className="mt-1.5 flex items-center gap-2">
              <Delta pct={minutesDelta} />
              <span className="text-[11px] text-muted-foreground">
                · {formatNumber(callsCountMtd)} calls
              </span>
            </div>
          </div>
        </div>
        <Link
          href="/usage"
          className="shrink-0 text-xs font-medium text-muted-foreground transition-colors hover:text-primary"
        >
          Full usage →
        </Link>
      </div>
      <div className="mt-3 flex-1">
        <Sparkline data={sparklineData} />
      </div>
      <div className="mt-1 flex justify-between text-[10.5px] text-muted-foreground">
        <span>{sparklineData[0]?.date}</span>
        <span>{sparklineData.at(-1)?.date}</span>
      </div>
    </div>
  );
}

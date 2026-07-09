import { CircleCheck, Frown, ShieldCheck } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CallListItem } from "@/types/api";

/** Calls worth a human look: negative sentiment or an unmet goal. Computed
 * client-of-RSC-side from a recent-calls page — no dedicated backend filter
 * exists yet, and this list is short-lived by nature (last N calls only). */
export function NeedsAttention({ calls }: { calls: CallListItem[] }) {
  const flagged = calls.filter(
    (c) => c.sentiment === "negative" || c.goal_achieved === false,
  );

  if (flagged.length === 0) {
    return (
      <EmptyState
        icon={ShieldCheck}
        title="Nothing needs attention"
        description="No recent calls with negative sentiment or an unmet goal."
        className="py-10"
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {flagged.slice(0, 5).map((call) => {
        const critical = call.sentiment === "negative";
        return (
          <Link
            key={call.id}
            href={`/calls/${call.id}`}
            className={cn(
              "flex items-center gap-3 rounded-xl border-l-[3px] py-2.5 pr-3 pl-3 outline-none transition-colors",
              critical
                ? "border-l-destructive bg-destructive/[0.05] hover:bg-destructive/[0.09]"
                : "border-l-warning bg-warning/[0.05] hover:bg-warning/[0.09]",
              "focus-visible:ring-2 focus-visible:ring-ring",
            )}
          >
            <span
              className={cn(
                "flex size-8 shrink-0 items-center justify-center rounded-lg border bg-card",
                critical ? "text-destructive" : "text-warning",
              )}
            >
              <Frown className="size-4" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium">
                {call.caller_id ?? "Web caller"}
              </span>
              <span className="block text-xs text-muted-foreground">
                {formatRelative(call.started_at)}
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-1.5">
              {critical && (
                <span className="rounded-md bg-destructive/10 px-2 py-1 text-[11px] font-semibold text-destructive">
                  Negative
                </span>
              )}
              {call.goal_achieved === false && (
                <span className="rounded-md bg-warning/10 px-2 py-1 text-[11px] font-semibold text-warning">
                  Goal not met
                </span>
              )}
            </span>
          </Link>
        );
      })}
      {flagged.length > 5 && (
        <div className="py-1 text-center text-xs text-muted-foreground">
          <CircleCheck className="mr-1 inline size-3.5" />
          {flagged.length - 5} more in the last {calls.length} calls
        </div>
      )}
    </div>
  );
}

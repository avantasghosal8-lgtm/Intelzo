import { ArrowDownLeft, ArrowUpRight, PhoneOff } from "lucide-react";
import Link from "next/link";

import { CallStatusBadge } from "@/components/calls/call-status-badge";
import { EmptyState } from "@/components/empty-state";
import { formatDuration, formatRelative } from "@/lib/format";
import type { CallListItem } from "@/types/api";

/** Compact activity feed for the dashboard — one row per call, linked to
 * its detail page. Server component: receives data, renders static HTML. */
export function RecentCalls({ calls }: { calls: CallListItem[] }) {
  if (calls.length === 0) {
    return (
      <EmptyState
        icon={PhoneOff}
        title="No calls yet"
        description="Once your agent takes its first call, it will show up here with a transcript."
        className="py-10"
      />
    );
  }

  return (
    <div className="flex flex-col gap-1">
      {calls.map((call) => (
        <Link
          key={call.id}
          href={`/calls/${call.id}`}
          className="flex items-center gap-3 rounded-xl px-2 py-2 outline-none transition-colors hover:bg-muted/60 focus-visible:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
            {call.direction === "outbound" ? (
              <ArrowUpRight className="size-4" />
            ) : (
              <ArrowDownLeft className="size-4" />
            )}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium">
              {call.caller_id ?? "Web caller"}
            </span>
            <span className="block text-xs text-muted-foreground">
              {formatRelative(call.started_at)}
            </span>
          </span>
          <span className="hidden text-xs tabular-nums text-muted-foreground sm:block">
            {formatDuration(call.duration_seconds)}
          </span>
          <CallStatusBadge status={call.status} />
        </Link>
      ))}
    </div>
  );
}

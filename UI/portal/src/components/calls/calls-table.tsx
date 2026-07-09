import Link from "next/link";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { CallListItem } from "@/types/api";

import { CallStatusBadge } from "./call-status-badge";

function formatDuration(seconds: number | null): string {
  if (seconds === null) return "—";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function CallsTable({ calls }: { calls: CallListItem[] }) {
  if (calls.length === 0) {
    return (
      <div className="rounded-lg border bg-card p-8 text-center text-sm text-muted-foreground">
        No calls yet.
      </div>
    );
  }

  return (
    <div className="rounded-lg border bg-card">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Started</TableHead>
            <TableHead>Direction</TableHead>
            <TableHead>Caller</TableHead>
            <TableHead>Duration</TableHead>
            <TableHead>Status</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {calls.map((call) => (
            <TableRow key={call.id} className="cursor-pointer">
              <TableCell>
                <Link href={`/calls/${call.id}`} className="block hover:underline">
                  {new Date(call.started_at).toLocaleString()}
                </Link>
              </TableCell>
              <TableCell className="capitalize">{call.direction}</TableCell>
              <TableCell>{call.caller_id ?? "—"}</TableCell>
              <TableCell className="tabular-nums">{formatDuration(call.duration_seconds)}</TableCell>
              <TableCell>
                <CallStatusBadge status={call.status} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

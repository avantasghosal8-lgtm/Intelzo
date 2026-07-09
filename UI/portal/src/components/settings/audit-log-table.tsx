"use client";

import { ScrollText } from "lucide-react";

import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAuditLog } from "@/hooks/use-audit-log";
import { formatDateTime } from "@/lib/format";
import type { AuditLogEntry } from "@/types/api";

// "connector.credentials_updated" -> "Connector credentials updated"
function humanizeAction(action: string): string {
  const label = action.replace(".", " ").replace(/_/g, " ");
  return label.charAt(0).toUpperCase() + label.slice(1);
}

const ACTOR_LABELS: Record<AuditLogEntry["actor_type"], string> = {
  user: "User",
  platform_admin: "Platform admin",
  service: "Service",
};

function shortId(id: string): string {
  return id.length > 8 ? `…${id.slice(-8)}` : id;
}

export function AuditLogTable() {
  const { data: entries, isLoading } = useAuditLog();

  if (isLoading || !entries) return <Skeleton className="h-64 w-full" />;

  if (entries.length === 0) {
    return (
      <EmptyState
        icon={ScrollText}
        title="No activity yet"
        description="Config-changing actions in this workspace — role changes, API keys, connectors, phone numbers — will show up here."
        className="py-8"
      />
    );
  }

  return (
    <div className="rounded-xl border bg-card">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Action</TableHead>
            <TableHead>Target</TableHead>
            <TableHead>Actor</TableHead>
            <TableHead>When</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {entries.map((entry) => (
            <TableRow key={entry.id}>
              <TableCell className="font-medium">{humanizeAction(entry.action)}</TableCell>
              <TableCell className="text-xs text-muted-foreground">
                {entry.target_type} <span className="font-mono">{shortId(entry.target_id)}</span>
              </TableCell>
              <TableCell>
                <div className="flex items-center gap-1.5">
                  <Badge variant="secondary" className="text-[10px]">
                    {ACTOR_LABELS[entry.actor_type]}
                  </Badge>
                  <span className="font-mono text-xs text-muted-foreground">{shortId(entry.actor_id)}</span>
                </div>
              </TableCell>
              <TableCell className="text-xs text-muted-foreground">{formatDateTime(entry.created_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

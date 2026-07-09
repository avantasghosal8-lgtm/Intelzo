"use client";

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type OnChangeFn,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import {
  ArrowDown,
  ArrowDownLeft,
  ArrowUp,
  ArrowUpDown,
  ArrowUpRight,
  CircleCheck,
  CircleX,
  Columns3,
  Frown,
  Meh,
  Smile,
} from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDateTime, formatDuration, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CallListItem } from "@/types/api";

import { CallStatusBadge } from "./call-status-badge";

function SortableHeader({
  label,
  sorted,
  onToggle,
}: {
  label: string;
  sorted: false | "asc" | "desc";
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className="inline-flex items-center gap-1 rounded-sm outline-none transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
    >
      {label}
      {sorted === "asc" ? (
        <ArrowUp className="size-3.5" />
      ) : sorted === "desc" ? (
        <ArrowDown className="size-3.5" />
      ) : (
        <ArrowUpDown className="size-3.5 opacity-40" />
      )}
    </button>
  );
}

const COLUMN_LABELS: Record<string, string> = {
  started_at: "Started",
  direction: "Direction",
  caller_id: "Caller",
  duration_seconds: "Duration",
  status: "Status",
  sentiment: "Sentiment",
  goal_achieved: "Goal",
};

const SENTIMENT_ICON = { positive: Smile, neutral: Meh, negative: Frown } as const;
const SENTIMENT_COLOR = {
  positive: "text-success",
  neutral: "text-muted-foreground",
  negative: "text-destructive",
} as const;

export function buildColumns(): ColumnDef<CallListItem>[] {
  return [
    {
      accessorKey: "started_at",
      enableSorting: true,
      header: ({ column }) => (
        <SortableHeader
          label="Started"
          sorted={column.getIsSorted()}
          onToggle={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ row }) => (
        <div>
          <div className="text-[13px] font-medium">{formatRelative(row.original.started_at)}</div>
          <div className="text-xs text-muted-foreground">
            {formatDateTime(row.original.started_at)}
          </div>
        </div>
      ),
    },
    {
      accessorKey: "direction",
      enableSorting: false,
      header: "Direction",
      cell: ({ row }) => (
        <span className="inline-flex items-center gap-1.5 text-[13px] capitalize">
          {row.original.direction === "outbound" ? (
            <ArrowUpRight className="size-3.5 text-muted-foreground" />
          ) : (
            <ArrowDownLeft className="size-3.5 text-muted-foreground" />
          )}
          {row.original.direction}
        </span>
      ),
    },
    {
      accessorKey: "caller_id",
      enableSorting: false,
      header: "Caller",
      cell: ({ row }) => (
        <span className="font-mono text-[13px]">{row.original.caller_id ?? "Web caller"}</span>
      ),
    },
    {
      accessorKey: "duration_seconds",
      enableSorting: true,
      header: ({ column }) => (
        <SortableHeader
          label="Duration"
          sorted={column.getIsSorted()}
          onToggle={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ row }) => (
        <span className="tabular-nums">{formatDuration(row.original.duration_seconds)}</span>
      ),
    },
    {
      accessorKey: "status",
      enableSorting: true,
      header: ({ column }) => (
        <SortableHeader
          label="Status"
          sorted={column.getIsSorted()}
          onToggle={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ row }) => <CallStatusBadge status={row.original.status} />,
    },
    {
      accessorKey: "sentiment",
      enableSorting: false,
      header: "Sentiment",
      cell: ({ row }) => {
        const sentiment = row.original.sentiment;
        if (!sentiment) return <span className="text-xs text-muted-foreground">—</span>;
        const Icon = SENTIMENT_ICON[sentiment];
        return (
          <span className={cn("inline-flex items-center gap-1 text-[13px] capitalize", SENTIMENT_COLOR[sentiment])}>
            <Icon className="size-3.5" />
            {sentiment}
          </span>
        );
      },
    },
    {
      accessorKey: "goal_achieved",
      enableSorting: false,
      header: "Goal",
      cell: ({ row }) => {
        const goal = row.original.goal_achieved;
        if (goal === null) return <span className="text-xs text-muted-foreground">—</span>;
        return goal ? (
          <CircleCheck className="size-4 text-success" />
        ) : (
          <CircleX className="size-4 text-destructive" />
        );
      },
    },
  ];
}

export function ColumnToggle({
  visibility,
  onVisibilityChange,
}: {
  visibility: VisibilityState;
  onVisibilityChange: (v: VisibilityState) => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button variant="outline" size="sm">
            <Columns3 data-icon="inline-start" /> Columns
          </Button>
        }
      />
      <DropdownMenuContent align="end" className="w-44">
        <DropdownMenuLabel>Show columns</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {Object.keys(COLUMN_LABELS).map((id) => (
          <DropdownMenuCheckboxItem
            key={id}
            checked={visibility[id] !== false}
            onCheckedChange={(checked) => onVisibilityChange({ ...visibility, [id]: checked })}
          >
            {COLUMN_LABELS[id]}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function CallsDataTable({
  items,
  sorting,
  onSortingChange,
  columnVisibility,
  isRefreshing,
  transcriptQuery,
}: {
  items: CallListItem[];
  sorting: SortingState;
  onSortingChange: OnChangeFn<SortingState>;
  columnVisibility: VisibilityState;
  isRefreshing?: boolean;
  /** Carried into the call-detail link as `?hl=` so the transcript panel can
   * highlight the matching line — otherwise a transcript search narrows the
   * table to the right call but loses which line actually matched. */
  transcriptQuery?: string;
}) {
  const router = useRouter();
  const table = useReactTable({
    data: items,
    columns: buildColumns(),
    state: { sorting, columnVisibility },
    onSortingChange,
    // Sorting happens server-side (the API's `sort` param) — the table only
    // renders the order it was given.
    manualSorting: true,
    getCoreRowModel: getCoreRowModel(),
  });
  const detailHref = (id: string) =>
    transcriptQuery ? `/calls/${id}?hl=${encodeURIComponent(transcriptQuery)}` : `/calls/${id}`;

  return (
    <div className="overflow-x-auto rounded-xl border bg-card">
      <Table className={isRefreshing ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <TableHeader className="sticky top-0 z-10 bg-card">
          {table.getHeaderGroups().map((hg) => (
            <TableRow key={hg.id}>
              {hg.headers.map((header) => (
                <TableHead key={header.id} className="whitespace-nowrap">
                  {header.isPlaceholder
                    ? null
                    : flexRender(header.column.columnDef.header, header.getContext())}
                </TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow
              key={row.id}
              tabIndex={0}
              className="cursor-pointer focus-visible:bg-muted/60 focus-visible:outline-none"
              onClick={() => router.push(detailHref(row.original.id))}
              onKeyDown={(e) => {
                if (e.key === "Enter") router.push(detailHref(row.original.id));
              }}
            >
              {row.getVisibleCells().map((cell) => (
                <TableCell key={cell.id}>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

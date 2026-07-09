"use client";

import type { SortingState, VisibilityState } from "@tanstack/react-table";
import {
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  Download,
  FileSearch,
  Phone,
  Search,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { DateRange } from "react-day-picker";

import { CallsDataTable, ColumnToggle } from "@/components/calls/calls-data-table";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { buildCallParams, useCalls } from "@/hooks/use-calls";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const STATUS_OPTIONS = ["completed", "active", "ringing", "failed", "no_answer"];
const PRESETS = [
  { id: "7d", label: "7 days" },
  { id: "30d", label: "30 days" },
  { id: "all", label: "All time" },
] as const;
type Preset = (typeof PRESETS)[number]["id"] | "custom";

function startOfDay(d: Date): Date {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  return x;
}

export default function CallsPage() {
  const [status, setStatus] = useState<string | null>(null);
  const [preset, setPreset] = useState<Preset>("30d");
  const [customRange, setCustomRange] = useState<DateRange | undefined>();
  const [rangeOpen, setRangeOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [transcriptSearch, setTranscriptSearch] = useState("");
  const [transcriptQ, setTranscriptQ] = useState("");
  const [sorting, setSorting] = useState<SortingState>([{ id: "started_at", desc: true }]);
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({});
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  // Debounce free-text search so we don't refetch per keystroke.
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    const t = setTimeout(() => {
      setTranscriptQ(transcriptSearch.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [transcriptSearch]);

  // Memoized so the queryKey stays stable across renders — an inline
  // `new Date()` here would change the key every render and the query
  // would never settle (the exact bug /usage had in Phase 3).
  const { from, to } = useMemo(() => {
    const now = new Date();
    if (preset === "7d") return { from: startOfDay(new Date(now.getTime() - 6 * 86400000)).toISOString(), to: undefined };
    if (preset === "30d") return { from: startOfDay(new Date(now.getTime() - 29 * 86400000)).toISOString(), to: undefined };
    if (preset === "custom" && customRange?.from) {
      const end = customRange.to ?? customRange.from;
      const endInclusive = new Date(startOfDay(end).getTime() + 86400000 - 1);
      return { from: startOfDay(customRange.from).toISOString(), to: endInclusive.toISOString() };
    }
    return { from: undefined, to: undefined };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, customRange?.from?.getTime(), customRange?.to?.getTime()]);

  const sort = sorting[0] ? `${sorting[0].desc ? "-" : ""}${sorting[0].id}` : "-started_at";

  const { data, isLoading, isFetching } = useCalls({
    status: status ?? undefined,
    q: q || undefined,
    transcriptQ: transcriptQ || undefined,
    from,
    to,
    sort,
    page,
    pageSize,
  });

  const totalPages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;
  const hasFilters = Boolean(status || q || transcriptQ || preset !== "all");

  const exportHref = useMemo(() => {
    const params = buildCallParams({
      status: status ?? undefined,
      q: q || undefined,
      transcriptQ: transcriptQ || undefined,
      from,
      to,
    });
    const qs = params.toString();
    return `/api/backend/calls/export.csv${qs ? `?${qs}` : ""}`;
  }, [status, q, transcriptQ, from, to]);

  const customLabel =
    customRange?.from &&
    `${customRange.from.toLocaleDateString("en-IN", { day: "numeric", month: "short" })} – ${(customRange.to ?? customRange.from).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Calls"
        description="Every conversation your agent has taken, searchable and exportable."
        actions={
          <>
            <ColumnToggle visibility={columnVisibility} onVisibilityChange={setColumnVisibility} />
            <Button
              variant="outline"
              size="sm"
              nativeButton={false}
              render={<a href={exportHref} download />}
            >
              <Download data-icon="inline-start" /> Export CSV
            </Button>
          </>
        }
      />

      {/* Filter row */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search caller number…"
            className="h-8 w-56 pl-8"
          />
          {search && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => setSearch("")}
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <div className="relative">
          <FileSearch className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={transcriptSearch}
            onChange={(e) => setTranscriptSearch(e.target.value)}
            placeholder="Search transcript…"
            className="h-8 w-56 pl-8"
          />
          {transcriptSearch && (
            <button
              type="button"
              aria-label="Clear transcript search"
              onClick={() => setTranscriptSearch("")}
              className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>

        <div className="flex items-center rounded-lg border p-0.5">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => {
                setPreset(p.id);
                setPage(1);
              }}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                preset === p.id
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {p.label}
            </button>
          ))}
          <Popover open={rangeOpen} onOpenChange={setRangeOpen}>
            <PopoverTrigger
              render={
                <button
                  type="button"
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                    preset === "custom"
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                />
              }
            >
              <CalendarRange className="size-3.5" />
              {preset === "custom" && customLabel ? customLabel : "Custom"}
            </PopoverTrigger>
            <PopoverContent className="w-auto p-0" align="start">
              <Calendar
                mode="range"
                selected={customRange}
                onSelect={(range) => {
                  setCustomRange(range);
                  if (range?.from) {
                    setPreset("custom");
                    setPage(1);
                  }
                  if (range?.from && range?.to) setRangeOpen(false);
                }}
                numberOfMonths={1}
                disabled={{ after: new Date() }}
              />
            </PopoverContent>
          </Popover>
        </div>

        <Select
          value={status ?? "all"}
          onValueChange={(v) => {
            if (!v) return;
            setStatus(v === "all" ? null : v);
            setPage(1);
          }}
        >
          <SelectTrigger size="sm" className="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            {STATUS_OPTIONS.map((s) => (
              <SelectItem key={s} value={s}>
                {s.replace(/_/g, " ")}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {isLoading || !data ? (
        <div className="space-y-2 rounded-xl border bg-card p-4">
          <Skeleton className="h-8 w-full" />
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Phone}
          title={hasFilters ? "No calls match these filters" : "No calls yet"}
          description={
            hasFilters
              ? "Try widening the date range or clearing the search."
              : "Once your agent takes its first call it will appear here, transcript included."
          }
          action={
            hasFilters ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setStatus(null);
                  setSearch("");
                  setTranscriptSearch("");
                  setPreset("all");
                  setPage(1);
                }}
              >
                Clear filters
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <CallsDataTable
            items={data.items}
            sorting={sorting}
            onSortingChange={(updater) => {
              setSorting(updater);
              setPage(1);
            }}
            columnVisibility={columnVisibility}
            isRefreshing={isFetching}
            transcriptQuery={transcriptQ || undefined}
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">
              {formatNumber(data.total)} calls · page {page} of {totalPages}
            </span>
            <div className="flex items-center gap-2">
              <Select
                value={String(pageSize)}
                onValueChange={(v) => {
                  if (!v) return;
                  setPageSize(Number(v));
                  setPage(1);
                }}
              >
                <SelectTrigger size="sm" className="w-28">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[10, 20, 50].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n} per page
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="Previous page"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                <ChevronLeft />
              </Button>
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="Next page"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                <ChevronRight />
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

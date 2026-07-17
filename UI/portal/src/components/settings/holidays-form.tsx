"use client";

import { CalendarOff, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useTenant, useUpdateTenant } from "@/hooks/use-tenant";

const WEEKDAYS: { code: string; label: string }[] = [
  { code: "mon", label: "Monday" },
  { code: "tue", label: "Tuesday" },
  { code: "wed", label: "Wednesday" },
  { code: "thu", label: "Thursday" },
  { code: "fri", label: "Friday" },
  { code: "sat", label: "Saturday" },
  { code: "sun", label: "Sunday" },
];

export function HolidaysForm() {
  const { data: tenant, isLoading } = useTenant();
  const updateMutation = useUpdateTenant();
  const [weekly, setWeekly] = useState<string[]>([]);
  const [dates, setDates] = useState<string[]>([]);
  const [newDate, setNewDate] = useState("");

  useEffect(() => {
    if (tenant) {
      setWeekly(tenant.holidays?.weekly ?? []);
      setDates(tenant.holidays?.dates ?? []);
    }
  }, [tenant]);

  if (isLoading || !tenant) return <Skeleton className="h-64 w-full max-w-xl" />;

  function toggleWeekday(code: string) {
    setWeekly((prev) => (prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]));
  }

  function addDate() {
    if (!newDate) return;
    if (dates.includes(newDate)) {
      setNewDate("");
      return;
    }
    setDates((prev) => [...prev, newDate].sort());
    setNewDate("");
  }

  async function handleSave() {
    try {
      await updateMutation.mutateAsync({ holidays: { weekly, dates } });
      toast.success("Holidays updated — the AI will avoid booking on these days");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update holidays");
    }
  }

  return (
    <div className="max-w-xl space-y-6">
      <p className="text-sm text-muted-foreground">
        The AI receptionist checks this list before booking. On a weekly closure or a listed
        date it tells the caller it&apos;s a holiday and offers the nearest open day instead.
      </p>

      <div className="space-y-3">
        <Label>Weekly closures</Label>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {WEEKDAYS.map((d) => (
            <label
              key={d.code}
              className="flex cursor-pointer items-center gap-2 rounded-md border p-2 text-sm hover:bg-accent"
            >
              <Checkbox checked={weekly.includes(d.code)} onCheckedChange={() => toggleWeekday(d.code)} />
              {d.label}
            </label>
          ))}
        </div>
      </div>

      <div className="space-y-3">
        <Label>Specific holiday dates</Label>
        <div className="flex items-center gap-2">
          <Input
            type="date"
            value={newDate}
            onChange={(e) => setNewDate(e.target.value)}
            className="max-w-[200px]"
          />
          <Button type="button" variant="outline" size="sm" onClick={addDate} disabled={!newDate}>
            <Plus data-icon="inline-start" /> Add
          </Button>
        </div>
        {dates.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            <CalendarOff className="mr-1 inline size-4" /> No specific dates added — festivals and
            one-off closures go here.
          </p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {dates.map((d) => (
              <Badge key={d} variant="secondary" className="gap-1 pr-1">
                {d}
                <button
                  type="button"
                  aria-label={`Remove ${d}`}
                  className="rounded-full p-0.5 hover:bg-muted-foreground/20"
                  onClick={() => setDates((prev) => prev.filter((x) => x !== d))}
                >
                  <X className="size-3" />
                </button>
              </Badge>
            ))}
          </div>
        )}
      </div>

      <Button onClick={handleSave} disabled={updateMutation.isPending}>
        Save holidays
      </Button>
    </div>
  );
}

"use client";

import { Phone } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useAssignNumber,
  useAvailableNumbers,
  useMyNumbers,
  useReleaseNumber,
} from "@/hooks/use-did-pool";
import { ApiError } from "@/lib/api-client";

export function PhoneNumbersTable() {
  const { data: mine, isLoading: mineLoading } = useMyNumbers();
  const { data: available, isLoading: availableLoading } = useAvailableNumbers();
  const assignMutation = useAssignNumber();
  const releaseMutation = useReleaseNumber();

  async function handleAssign(number: string) {
    try {
      await assignMutation.mutateAsync(number);
      toast.success(`${number} assigned to your workspace`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to assign number");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h3 className="mb-1 text-sm font-semibold">Your numbers</h3>
        <p className="mb-3 text-xs text-muted-foreground">
          Assigned to this workspace — build an endpoint on Endpoints to configure what happens
          when someone calls one.
        </p>
        {mineLoading || !mine ? (
          <Skeleton className="h-24 w-full" />
        ) : mine.length === 0 ? (
          <EmptyState
            icon={Phone}
            title="No numbers yet"
            description="Claim a number from the pool below to get started with phone calls."
            className="py-8"
          />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {mine.map((n) => (
              <div key={n.number} className="rounded-xl border bg-card p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
                      <Phone className="size-4 text-primary" />
                    </span>
                    <div>
                      <div className="font-mono text-[13px] font-medium">{n.number}</div>
                      <div className="text-xs text-muted-foreground capitalize">{n.provider}</div>
                    </div>
                  </div>
                  {n.monthly_cost_inr !== null && (
                    <Badge variant="secondary" className="text-[10px]">
                      ₹{n.monthly_cost_inr}/mo
                    </Badge>
                  )}
                </div>
                <div className="mt-3 border-t pt-3">
                  <ConfirmDialog
                    trigger={
                      <Button size="sm" variant="outline" className="w-full">
                        Release
                      </Button>
                    }
                    title="Release this number?"
                    description={`"${n.number}" will stop being assigned to your workspace after a 30-day cooling-off period. Any endpoint built on it will need a new number.`}
                    confirmLabel="Release"
                    onConfirm={async () => {
                      try {
                        await releaseMutation.mutateAsync(n.number);
                      } catch (err) {
                        toast.error(err instanceof Error ? err.message : "Failed to release");
                        throw err;
                      }
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div>
        <h3 className="mb-1 text-sm font-semibold">Available in the pool</h3>
        <p className="mb-3 text-xs text-muted-foreground">
          Platform-owned numbers ready to claim — assignment is instant, no per-number provider
          onboarding needed.
        </p>
        {availableLoading || !available ? (
          <Skeleton className="h-16 w-full" />
        ) : available.length === 0 ? (
          <p className="rounded-lg border border-dashed p-4 text-center text-xs text-muted-foreground">
            No numbers available right now — ask us to add more to the pool.
          </p>
        ) : (
          <div className="divide-y rounded-xl border bg-card">
            {available.map((n) => (
              <div key={n.number} className="flex items-center justify-between gap-3 px-4 py-2.5">
                <div className="flex items-center gap-2.5">
                  <span className="font-mono text-[13px]">{n.number}</span>
                  <span className="text-xs text-muted-foreground capitalize">{n.provider}</span>
                  {n.monthly_cost_inr !== null && (
                    <span className="text-xs text-muted-foreground">₹{n.monthly_cost_inr}/mo</span>
                  )}
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => handleAssign(n.number)}
                  disabled={assignMutation.isPending}
                >
                  Claim
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAdminPlans } from "@/hooks/use-admin-plans";
import { useAdminTenants, useAssignTenantPlan } from "@/hooks/use-admin-tenants";
import { AdminApiError } from "@/lib/admin-api-client";
import { formatDateTime } from "@/lib/format";
import type { AdminTenant } from "@/types/api";

function AssignPlanDialog({ tenant }: { tenant: AdminTenant }) {
  const [open, setOpen] = useState(false);
  const [planId, setPlanId] = useState<string>(tenant.plan_id ?? "");
  const { data: plans } = useAdminPlans();
  const assignMutation = useAssignTenantPlan();

  const activePlans = (plans ?? []).filter((p) => p.is_active || p.id === tenant.plan_id);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!planId) return;
    try {
      await assignMutation.mutateAsync({ tenantId: tenant.id, planId });
      toast.success(`${tenant.name} assigned to plan`);
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to assign plan");
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline">Change plan</Button>} />
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Assign plan — {tenant.name}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <p className="text-sm text-muted-foreground">
            The stand-in for "customer paid via bank transfer/invoice, now activate their plan" until a
            real payment gateway exists.
          </p>
          <Select value={planId} onValueChange={(v) => v && setPlanId(v)}>
            <SelectTrigger>
              <SelectValue placeholder="Select a plan" />
            </SelectTrigger>
            <SelectContent>
              {activePlans.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.name} — ₹{p.price_inr_month}/mo
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <DialogFooter>
            <Button type="submit" disabled={!planId || assignMutation.isPending}>
              Assign
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function TenantsTable() {
  const { data: tenants, isLoading } = useAdminTenants();

  if (isLoading || !tenants) {
    return <Skeleton className="h-56 w-full" />;
  }

  return (
    <div className="rounded-xl border bg-card">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Tenant</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Plan</TableHead>
            <TableHead>Created</TableHead>
            <TableHead className="text-right">Action</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {tenants.map((t) => (
            <TableRow key={t.id}>
              <TableCell className="font-medium">
                {t.name}
                <div className="text-xs text-muted-foreground">{t.slug}</div>
              </TableCell>
              <TableCell>
                <Badge variant={t.status === "active" ? "secondary" : "destructive"} className="text-[10px]">
                  {t.status}
                </Badge>
              </TableCell>
              <TableCell>
                {t.plan_name ?? <span className="text-muted-foreground">No plan</span>}
              </TableCell>
              <TableCell className="text-muted-foreground">{formatDateTime(t.created_at)}</TableCell>
              <TableCell className="text-right">
                <AssignPlanDialog tenant={t} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

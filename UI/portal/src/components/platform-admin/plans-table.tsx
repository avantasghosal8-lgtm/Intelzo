"use client";

import { Pencil, Plus } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAdminPlans, useCreateAdminPlan, useUpdateAdminPlan } from "@/hooks/use-admin-plans";
import { AdminApiError } from "@/lib/admin-api-client";
import { formatNumber } from "@/lib/format";
import type { PlanCatalogEntry, PlanCatalogInput } from "@/types/api";

function emptyForm(): PlanCatalogInput {
  return {
    name: "",
    price_inr_month: 15000,
    included_call_minutes: 3000,
    included_tts_chars: 1_500_000,
    included_stt_seconds: 180_000,
    overage_policy: { soft_pct: 80, hard_pct: 110, overage_rates: { call_minute_inr: 4 } },
  };
}

function PlanFormFields({ form, onChange }: { form: PlanCatalogInput; onChange: (f: PlanCatalogInput) => void }) {
  return (
    <>
      <div className="space-y-2">
        <Label>Name</Label>
        <Input required value={form.name} onChange={(e) => onChange({ ...form, name: e.target.value })} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label>Price (₹/month)</Label>
          <Input
            type="number"
            required
            value={form.price_inr_month}
            onChange={(e) => onChange({ ...form, price_inr_month: Number(e.target.value) })}
          />
        </div>
        <div className="space-y-2">
          <Label>Overage rate (₹/min)</Label>
          <Input
            type="number"
            value={form.overage_policy.overage_rates?.call_minute_inr ?? 0}
            onChange={(e) =>
              onChange({
                ...form,
                overage_policy: {
                  ...form.overage_policy,
                  overage_rates: { call_minute_inr: Number(e.target.value) },
                },
              })
            }
          />
        </div>
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div className="space-y-2">
          <Label>Included minutes</Label>
          <Input
            type="number"
            required
            value={form.included_call_minutes}
            onChange={(e) => onChange({ ...form, included_call_minutes: Number(e.target.value) })}
          />
        </div>
        <div className="space-y-2">
          <Label>Included STT sec</Label>
          <Input
            type="number"
            required
            value={form.included_stt_seconds}
            onChange={(e) => onChange({ ...form, included_stt_seconds: Number(e.target.value) })}
          />
        </div>
        <div className="space-y-2">
          <Label>Included TTS chars</Label>
          <Input
            type="number"
            required
            value={form.included_tts_chars}
            onChange={(e) => onChange({ ...form, included_tts_chars: Number(e.target.value) })}
          />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label>Soft alert %</Label>
          <Input
            type="number"
            value={form.overage_policy.soft_pct ?? 80}
            onChange={(e) =>
              onChange({ ...form, overage_policy: { ...form.overage_policy, soft_pct: Number(e.target.value) } })
            }
          />
        </div>
        <div className="space-y-2">
          <Label>Hard limit %</Label>
          <Input
            type="number"
            value={form.overage_policy.hard_pct ?? 110}
            onChange={(e) =>
              onChange({ ...form, overage_policy: { ...form.overage_policy, hard_pct: Number(e.target.value) } })
            }
          />
        </div>
      </div>
    </>
  );
}

function NewPlanDialog() {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<PlanCatalogInput>(emptyForm());
  const createMutation = useCreateAdminPlan();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await createMutation.mutateAsync(form);
      toast.success("Plan created");
      setOpen(false);
      setForm(emptyForm());
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to create plan");
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger
        render={
          <Button size="sm">
            <Plus data-icon="inline-start" /> New plan
          </Button>
        }
      />
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>New plan tier</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <PlanFormFields form={form} onChange={setForm} />
          <DialogFooter>
            <Button type="submit" disabled={createMutation.isPending}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function EditPlanDialog({ plan }: { plan: PlanCatalogEntry }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<PlanCatalogInput>(plan);
  const updateMutation = useUpdateAdminPlan();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await updateMutation.mutateAsync({ id: plan.id, body: form });
      toast.success("Plan updated");
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to update plan");
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        setOpen(v);
        if (v) setForm(plan);
      }}
    >
      <DialogTrigger render={<Button size="icon-sm" variant="outline" aria-label="Edit plan"><Pencil /></Button>} />
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Edit {plan.name}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <PlanFormFields form={form} onChange={setForm} />
          <DialogFooter>
            <Button type="submit" disabled={updateMutation.isPending}>
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ActiveToggle({ plan }: { plan: PlanCatalogEntry }) {
  const updateMutation = useUpdateAdminPlan();

  async function handleToggle(checked: boolean) {
    try {
      await updateMutation.mutateAsync({ id: plan.id, body: { is_active: checked } });
      toast.success(checked ? "Plan reactivated" : "Plan retired");
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to update plan");
    }
  }

  return <Switch checked={plan.is_active} onCheckedChange={handleToggle} disabled={updateMutation.isPending} />;
}

export function PlansTable() {
  const { data: plans, isLoading } = useAdminPlans();

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <NewPlanDialog />
      </div>
      {isLoading || !plans ? (
        <Skeleton className="h-56 w-full" />
      ) : (
        <div className="rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Plan</TableHead>
                <TableHead>Price</TableHead>
                <TableHead>Minutes</TableHead>
                <TableHead>STT sec</TableHead>
                <TableHead>TTS chars</TableHead>
                <TableHead>Overage</TableHead>
                <TableHead>Active</TableHead>
                <TableHead className="text-right">Edit</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {plans.map((plan) => (
                <TableRow key={plan.id}>
                  <TableCell className="font-medium">
                    {plan.name}
                    {!plan.is_active && (
                      <Badge variant="secondary" className="ml-2 text-[10px]">
                        Retired
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>₹{formatNumber(plan.price_inr_month)}/mo</TableCell>
                  <TableCell>{formatNumber(plan.included_call_minutes)}</TableCell>
                  <TableCell>{formatNumber(plan.included_stt_seconds)}</TableCell>
                  <TableCell>{formatNumber(plan.included_tts_chars)}</TableCell>
                  <TableCell className="text-muted-foreground">
                    ₹{plan.overage_policy.overage_rates?.call_minute_inr ?? 0}/min over{" "}
                    {plan.overage_policy.hard_pct ?? 110}%
                  </TableCell>
                  <TableCell>
                    <ActiveToggle plan={plan} />
                  </TableCell>
                  <TableCell className="text-right">
                    <EditPlanDialog plan={plan} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

"use client";

import { Download, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAdminInvoices, useAdminMargin, useUpdateInvoiceStatus } from "@/hooks/use-admin-margin";
import { useAdminTenants } from "@/hooks/use-admin-tenants";
import { adminApi, AdminApiError } from "@/lib/admin-api-client";
import { formatNumber } from "@/lib/format";
import { useQueryClient } from "@tanstack/react-query";

const NEXT_STATUS: Record<string, "issued" | "paid" | undefined> = { draft: "issued", issued: "paid" };
const NEXT_STATUS_LABEL: Record<string, string> = { draft: "Mark issued", issued: "Mark paid" };

function currentMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

function inr(n: number): string {
  return `₹${formatNumber(Math.round(n))}`;
}

export function MarginReport() {
  const [month, setMonth] = useState(currentMonth());
  const { data: margin, isLoading: marginLoading } = useAdminMargin(month);
  const { data: invoices, isLoading: invoicesLoading } = useAdminInvoices(month);
  const { data: tenants } = useAdminTenants();
  const tenantName = (id: string) => tenants?.find((t) => t.id === id)?.name ?? id.slice(0, 8);
  const qc = useQueryClient();
  const [generating, setGenerating] = useState(false);
  const updateStatusMutation = useUpdateInvoiceStatus(month);
  const exportHref = useMemo(() => `/api/platform-admin/backend/invoices/export.csv?month=${month}`, [month]);

  async function handleUpdateStatus(id: string, status: "issued" | "paid") {
    try {
      await updateStatusMutation.mutateAsync({ id, status });
      toast.success(`Invoice marked ${status}`);
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to update invoice");
    }
  }

  async function handleGenerate() {
    setGenerating(true);
    try {
      const result = await adminApi.post<{ month: string; invoices_created: number }>(
        `/invoices/generate?month=${month}`,
      );
      toast.success(`${result.invoices_created} invoice(s) generated for ${month}`);
      await qc.invalidateQueries({ queryKey: ["admin-invoices", month] });
    } catch (err) {
      toast.error(err instanceof AdminApiError ? err.detail : "Failed to generate invoices");
    } finally {
      setGenerating(false);
    }
  }

  const totals = margin?.rows.reduce(
    (acc, r) => ({
      revenue: acc.revenue + r.revenue_inr,
      cost: acc.cost + r.total_cost_inr,
      margin: acc.margin + r.gross_margin_inr,
    }),
    { revenue: 0, cost: 0, margin: 0 },
  );

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Input
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
          className="w-40"
        />
        {totals && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <span>Revenue {inr(totals.revenue)}</span>
            <span>·</span>
            <span>Cost {inr(totals.cost)}</span>
            <span>·</span>
            <span className={totals.margin >= 0 ? "text-[var(--chart-good)]" : "text-destructive"}>
              Margin {inr(totals.margin)}
              {totals.revenue > 0 && ` (${((totals.margin / totals.revenue) * 100).toFixed(0)}%)`}
            </span>
          </div>
        )}
      </div>

      {marginLoading || !margin ? (
        <Skeleton className="h-56 w-full" />
      ) : margin.rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No active tenants for {month}.</p>
      ) : (
        <div className="rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Tenant</TableHead>
                <TableHead>Plan</TableHead>
                <TableHead>Revenue</TableHead>
                <TableHead>Vendor cost</TableHead>
                <TableHead>Infra share</TableHead>
                <TableHead>Total cost</TableHead>
                <TableHead>Gross margin</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {margin.rows.map((r) => (
                <TableRow key={r.tenant_id}>
                  <TableCell className="font-medium">{r.tenant_name}</TableCell>
                  <TableCell className="text-muted-foreground">{r.plan_name ?? "—"}</TableCell>
                  <TableCell>{inr(r.revenue_inr)}</TableCell>
                  <TableCell>{inr(r.vendor_cost_inr)}</TableCell>
                  <TableCell>{inr(r.infra_allocation_inr)}</TableCell>
                  <TableCell>{inr(r.total_cost_inr)}</TableCell>
                  <TableCell>
                    <span className={r.gross_margin_inr >= 0 ? "text-[var(--chart-good)]" : "text-destructive"}>
                      {inr(r.gross_margin_inr)}
                      {r.gross_margin_pct !== null && ` (${r.gross_margin_pct.toFixed(0)}%)`}
                    </span>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Invoices — {month}</h2>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" nativeButton={false} render={<a href={exportHref} download />}>
            <Download data-icon="inline-start" /> Export CSV
          </Button>
          <Button size="sm" variant="outline" onClick={handleGenerate} disabled={generating}>
            <RefreshCw className={generating ? "animate-spin" : ""} data-icon="inline-start" />
            Generate invoices
          </Button>
        </div>
      </div>
      {invoicesLoading || !invoices ? (
        <Skeleton className="h-32 w-full" />
      ) : invoices.length === 0 ? (
        <p className="text-sm text-muted-foreground">No invoices generated for {month} yet.</p>
      ) : (
        <div className="rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Tenant</TableHead>
                <TableHead>Plan amount</TableHead>
                <TableHead>Overage</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {invoices.map((inv) => {
                const next = NEXT_STATUS[inv.status];
                return (
                  <TableRow key={inv.id}>
                    <TableCell className="font-medium">{tenantName(inv.tenant_id)}</TableCell>
                    <TableCell>{inr(inv.plan_amount_inr)}</TableCell>
                    <TableCell>{inr(inv.overage_amount_inr)}</TableCell>
                    <TableCell>
                      <Badge variant="secondary" className="text-[10px] uppercase">
                        {inv.status}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right">
                      {next && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={updateStatusMutation.isPending}
                          onClick={() => handleUpdateStatus(inv.id, next)}
                        >
                          {NEXT_STATUS_LABEL[inv.status]}
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

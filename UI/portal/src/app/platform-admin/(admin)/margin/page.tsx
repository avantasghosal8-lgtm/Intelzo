import { MarginReport } from "@/components/platform-admin/margin-report";
import { PageHeader } from "@/components/page-header";

export default function AdminMarginPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Margin & invoices"
        description="Per-tenant revenue vs. vendor cost + infra allocation, and manual invoice generation."
      />
      <MarginReport />
    </div>
  );
}

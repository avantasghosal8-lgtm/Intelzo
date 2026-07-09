import { PageHeader } from "@/components/page-header";
import { TenantsTable } from "@/components/platform-admin/tenants-table";

export default function AdminTenantsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Tenants"
        description="Every tenant on the platform and which plan they're on. Assigning a plan here is the manual stand-in for a real-time payment-gateway purchase."
      />
      <TenantsTable />
    </div>
  );
}

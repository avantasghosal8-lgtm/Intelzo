import { PageHeader } from "@/components/page-header";
import { PlansTable } from "@/components/platform-admin/plans-table";

export default function AdminPlansPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Plan catalog"
        description="Tiers tenants can be assigned to. Retiring a plan hides it from new assignments without breaking existing ones."
      />
      <PlansTable />
    </div>
  );
}

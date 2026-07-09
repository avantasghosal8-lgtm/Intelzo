import { requireAdmin } from "@/lib/admin-auth-server";

import { AdminShell } from "@/components/platform-admin/admin-shell";

export default async function PlatformAdminLayout({ children }: { children: React.ReactNode }) {
  const admin = await requireAdmin();

  return <AdminShell email={admin.email}>{children}</AdminShell>;
}

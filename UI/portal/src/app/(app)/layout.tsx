import { AppShell } from "@/components/nav/app-shell";
import { requireUser } from "@/lib/auth-server";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const user = await requireUser();

  return (
    <AppShell role={user.role} email={user.email ?? ""} tenantName={user.tenant_name ?? "Intelzo"}>
      {children}
    </AppShell>
  );
}

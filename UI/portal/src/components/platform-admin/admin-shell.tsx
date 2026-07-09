"use client";

import { LogOut, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { BrandMark } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/platform-admin/plans", label: "Plan catalog" },
  { href: "/platform-admin/tenants", label: "Tenants" },
  { href: "/platform-admin/margin", label: "Margin & invoices" },
];

/** Deliberately not AppShell (components/nav/app-shell.tsx) — that shell is
 * built around a tenant JWT's role/sidebar model, which doesn't apply to a
 * platform admin (no tenant, no role rank). A visually distinct top-nav bar
 * signals "this is not the tenant portal" at a glance, per the phase-5 doc's
 * "clearly-separated section" requirement. */
export function AdminShell({ email, children }: { email: string; children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    await fetch("/api/platform-admin/auth/logout", { method: "POST" });
    router.push("/platform-admin/login");
    router.refresh();
  }

  return (
    <div className="min-h-dvh bg-muted/20">
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2">
              <BrandMark className="size-6" />
              <span className="flex items-center gap-1 text-sm font-semibold">
                <ShieldCheck className="size-3.5 text-primary" /> Platform Admin
              </span>
            </div>
            <nav className="flex items-center gap-1">
              {NAV.map((item) => {
                const active = pathname?.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                      active ? "bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-muted-foreground">{email}</span>
            <Button size="sm" variant="outline" onClick={handleLogout}>
              <LogOut data-icon="inline-start" /> Sign out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}

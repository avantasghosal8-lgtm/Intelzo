"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { BrandMark, BrandWordmark } from "@/components/brand";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { UserMenu } from "@/components/nav/user-menu";
import { useUsageSummary } from "@/hooks/use-usage";
import { hasRole } from "@/lib/roles";
import { cn } from "@/lib/utils";
import type { Role } from "@/types/api";

import { NAV_GROUPS } from "./nav-items";
import { useRole } from "./role-context";

interface SidebarProps {
  email: string;
  tenantName: string;
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  /** Called after a nav link is clicked — used to close the mobile drawer. */
  onNavigate?: () => void;
}

export function Sidebar({
  email,
  tenantName,
  collapsed = false,
  onToggleCollapsed,
  onNavigate,
}: SidebarProps) {
  const pathname = usePathname();
  const role: Role = useRole();
  const { data: summary } = useUsageSummary();

  return (
    <aside className="flex h-full w-full flex-col bg-sidebar text-sidebar-foreground">
      {/* Brand + collapse toggle */}
      <div className={cn("flex items-center gap-2 px-3 pt-3", collapsed && "flex-col px-2")}>
        <Link
          href="/dashboard"
          onClick={onNavigate}
          className="flex min-w-0 items-center gap-2 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <BrandMark />
          {!collapsed && <BrandWordmark />}
        </Link>
        {onToggleCollapsed && (
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={onToggleCollapsed}
            className={cn("text-muted-foreground", !collapsed && "ml-auto")}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </Button>
        )}
      </div>

      {/* Tenant context */}
      {!collapsed && (
        <div className="mx-3 mt-3 flex items-center justify-between gap-2 rounded-lg border border-sidebar-border bg-background/60 px-2.5 py-2">
          <span className="truncate text-[13px] font-medium">{tenantName}</span>
          {summary?.plan && (
            <Badge variant="secondary" className="shrink-0 text-[10px] uppercase tracking-wide">
              {summary.plan.name}
            </Badge>
          )}
        </div>
      )}

      {/* Nav groups */}
      <nav className={cn("flex-1 overflow-y-auto px-2 py-3", collapsed && "px-1.5")}>
        {NAV_GROUPS.map((group, gi) => {
          const items = group.items.filter((item) => hasRole(role, item.minRole));
          if (items.length === 0) return null;
          return (
            <div key={group.label ?? `group-${gi}`} className={cn(gi > 0 && "mt-4")}>
              {group.label && !collapsed && (
                <div className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wider text-muted-foreground/70">
                  {group.label}
                </div>
              )}
              <div className="space-y-0.5">
                {items.map((item) => {
                  const active =
                    pathname === item.href || pathname?.startsWith(`${item.href}/`);
                  const link = (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                        collapsed && "justify-center px-0 py-2",
                        active
                          ? "bg-primary/10 text-primary dark:bg-primary/15"
                          : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                      )}
                    >
                      <item.icon className="size-4 shrink-0" />
                      {!collapsed && <span className="truncate">{item.label}</span>}
                    </Link>
                  );
                  if (!collapsed) return link;
                  return (
                    <Tooltip key={item.href}>
                      <TooltipTrigger render={link} />
                      <TooltipContent side="right">{item.label}</TooltipContent>
                    </Tooltip>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      {/* Account */}
      <div className="border-t border-sidebar-border p-2">
        <UserMenu email={email} role={role} collapsed={collapsed} />
      </div>
    </aside>
  );
}

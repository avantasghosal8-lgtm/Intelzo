"use client";

import { useCallback, useEffect, useState } from "react";

import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { useKeyboardShortcuts } from "@/hooks/use-keyboard-shortcuts";
import { cn } from "@/lib/utils";
import type { Role } from "@/types/api";

import { CommandPalette } from "./command-palette";
import { RoleProvider } from "./role-context";
import { ShortcutsDialog } from "./shortcuts-dialog";
import { Sidebar } from "./sidebar";
import { Topbar } from "./topbar";

const COLLAPSE_KEY = "intelzo:sidebar-collapsed";

export function AppShell({
  role,
  email,
  tenantName,
  children,
}: {
  role: Role;
  email: string;
  tenantName: string;
  children: React.ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  useEffect(() => {
    setCollapsed(localStorage.getItem(COLLAPSE_KEY) === "1");
  }, []);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((prev) => {
      localStorage.setItem(COLLAPSE_KEY, prev ? "0" : "1");
      return !prev;
    });
  }, []);

  useKeyboardShortcuts({
    role,
    onOpenPalette: useCallback(() => setPaletteOpen(true), []),
    onOpenHelp: useCallback(() => setHelpOpen(true), []),
  });

  return (
    <RoleProvider role={role}>
      <div className="flex h-dvh w-full overflow-hidden">
        {/* Desktop sidebar rail */}
        <div
          className={cn(
            "hidden shrink-0 border-r transition-[width] duration-200 ease-in-out lg:block",
            collapsed ? "w-14" : "w-60",
          )}
        >
          <Sidebar
            email={email}
            tenantName={tenantName}
            collapsed={collapsed}
            onToggleCollapsed={toggleCollapsed}
          />
        </div>

        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar
            onOpenPalette={() => setPaletteOpen(true)}
            onOpenMobileNav={() => setMobileOpen(true)}
          />
          <main className="flex-1 overflow-y-auto">
            <div className="mx-auto w-full max-w-6xl p-4 sm:p-6 lg:p-8">{children}</div>
          </main>
        </div>
      </div>

      {/* Mobile navigation drawer */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-72 gap-0 p-0">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <Sidebar email={email} tenantName={tenantName} onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <ShortcutsDialog open={helpOpen} onOpenChange={setHelpOpen} />
    </RoleProvider>
  );
}

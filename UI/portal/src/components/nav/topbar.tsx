"use client";

import { Menu, Moon, Search, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment, useEffect, useState } from "react";

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Kbd, KbdGroup } from "@/components/ui/kbd";

import { SEGMENT_TITLES } from "./nav-items";

interface Crumb {
  label: string;
  href: string;
  last: boolean;
}

function crumbsFromPath(pathname: string): Crumb[] {
  const segments = pathname.split("/").filter(Boolean);
  return segments.map((seg, i) => {
    const isId = !(seg in SEGMENT_TITLES);
    return {
      label: isId ? `${seg.slice(0, 8)}…` : SEGMENT_TITLES[seg],
      href: `/${segments.slice(0, i + 1).join("/")}`,
      last: i === segments.length - 1,
    };
  });
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  // Render a stable icon until mounted — resolvedTheme is undefined on the
  // server, and switching icons after hydration avoids a mismatch warning.
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label="Toggle theme"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
      className="text-muted-foreground"
    >
      {mounted && resolvedTheme === "dark" ? <Sun /> : <Moon />}
    </Button>
  );
}

export function Topbar({
  onOpenPalette,
  onOpenMobileNav,
}: {
  onOpenPalette: () => void;
  onOpenMobileNav: () => void;
}) {
  const pathname = usePathname();
  const crumbs = crumbsFromPath(pathname ?? "/");

  return (
    <header className="sticky top-0 z-40 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur supports-backdrop-filter:bg-background/60">
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Open navigation"
        className="text-muted-foreground lg:hidden"
        onClick={onOpenMobileNav}
      >
        <Menu />
      </Button>

      <Breadcrumb className="min-w-0 flex-1">
        <BreadcrumbList className="flex-nowrap">
          {crumbs.map((crumb) => (
            <Fragment key={crumb.href}>
              <BreadcrumbItem className="min-w-0">
                {crumb.last ? (
                  <BreadcrumbPage className="truncate">{crumb.label}</BreadcrumbPage>
                ) : (
                  <BreadcrumbLink render={<Link href={crumb.href} />} className="truncate">
                    {crumb.label}
                  </BreadcrumbLink>
                )}
              </BreadcrumbItem>
              {!crumb.last && <BreadcrumbSeparator />}
            </Fragment>
          ))}
        </BreadcrumbList>
      </Breadcrumb>

      <button
        type="button"
        onClick={onOpenPalette}
        className="hidden h-8 w-56 items-center gap-2 rounded-lg border bg-muted/40 px-2.5 text-[13px] text-muted-foreground outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring sm:flex"
      >
        <Search className="size-3.5" />
        <span className="flex-1 text-left">Search or jump to…</span>
        <KbdGroup>
          <Kbd>⌘</Kbd>
          <Kbd>K</Kbd>
        </KbdGroup>
      </button>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Search"
        className="text-muted-foreground sm:hidden"
        onClick={onOpenPalette}
      >
        <Search />
      </Button>

      <ThemeToggle />
    </header>
  );
}

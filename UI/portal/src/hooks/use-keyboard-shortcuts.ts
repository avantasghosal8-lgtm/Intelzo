"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import { NAV_ITEMS } from "@/components/nav/nav-items";
import { hasRole } from "@/lib/roles";
import type { Role } from "@/types/api";

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return Boolean(
    target.closest("input, textarea, select, [contenteditable='true'], [role='dialog']"),
  );
}

/** Global shortcuts: ⌘K / Ctrl+K opens the palette, `g` then a letter jumps
 * to a page (g d → dashboard …), `?` opens the shortcut reference. */
export function useKeyboardShortcuts({
  role,
  onOpenPalette,
  onOpenHelp,
}: {
  role: Role;
  onOpenPalette: () => void;
  onOpenHelp: () => void;
}) {
  const router = useRouter();
  const pendingG = useRef<number | null>(null);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.isComposing || e.defaultPrevented) return;

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenPalette();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (isTypingTarget(e.target)) return;

      if (e.key === "?") {
        e.preventDefault();
        onOpenHelp();
        return;
      }

      const now = Date.now();
      if (pendingG.current && now - pendingG.current < 1200) {
        pendingG.current = null;
        const item = NAV_ITEMS.find(
          (i) => i.shortcut === e.key.toLowerCase() && hasRole(role, i.minRole),
        );
        if (item) {
          e.preventDefault();
          router.push(item.href);
        }
        return;
      }
      if (e.key.toLowerCase() === "g" && !e.shiftKey) {
        pendingG.current = now;
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [role, router, onOpenPalette, onOpenHelp]);
}

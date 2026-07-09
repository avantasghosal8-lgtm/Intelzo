"use client";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Kbd, KbdGroup } from "@/components/ui/kbd";
import { hasRole } from "@/lib/roles";

import { NAV_ITEMS } from "./nav-items";
import { useRole } from "./role-context";

function Row({ label, keys }: { label: string; keys: string[] }) {
  return (
    <div className="flex items-center justify-between gap-4 py-1.5">
      <span className="text-sm text-muted-foreground">{label}</span>
      <KbdGroup>
        {keys.map((k) => (
          <Kbd key={k}>{k}</Kbd>
        ))}
      </KbdGroup>
    </div>
  );
}

export function ShortcutsDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const role = useRole();

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
          <DialogDescription>Available anywhere in the portal.</DialogDescription>
        </DialogHeader>
        <div className="divide-y">
          <Row label="Search / command palette" keys={["⌘", "K"]} />
          {NAV_ITEMS.filter((i) => i.shortcut && hasRole(role, i.minRole)).map((item) => (
            <Row key={item.href} label={`Go to ${item.label}`} keys={["G", item.shortcut!.toUpperCase()]} />
          ))}
          <Row label="This reference" keys={["?"]} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

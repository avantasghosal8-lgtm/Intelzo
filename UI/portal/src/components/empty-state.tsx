import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

/** Shared designed empty state: soft concentric rings behind an icon, a
 * headline, one line of guidance, and an optional call to action. */
export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-1 rounded-xl border border-dashed px-6 py-14 text-center",
        className,
      )}
    >
      <div className="relative mb-4 flex size-20 items-center justify-center">
        <div className="absolute inset-0 rounded-full bg-primary/5" />
        <div className="absolute inset-3 rounded-full bg-primary/10" />
        <div className="relative flex size-11 items-center justify-center rounded-full bg-primary/15">
          <Icon className="size-5 text-primary" />
        </div>
      </div>
      <h3 className="text-sm font-semibold">{title}</h3>
      {description && (
        <p className="max-w-sm text-[13px] text-balance text-muted-foreground">{description}</p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

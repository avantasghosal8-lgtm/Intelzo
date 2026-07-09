import { cn } from "@/lib/utils";

/** Status chip with a semantic color dot — readable in both themes, and the
 * label (not just color) always carries the meaning. */
const STATUS_STYLES: Record<string, { dot: string; text: string }> = {
  completed: { dot: "bg-success", text: "text-success" },
  active: { dot: "bg-info animate-pulse", text: "text-info" },
  answered: { dot: "bg-info", text: "text-info" },
  ringing: { dot: "bg-warning animate-pulse", text: "text-warning" },
  failed: { dot: "bg-destructive", text: "text-destructive" },
  no_answer: { dot: "bg-muted-foreground", text: "text-muted-foreground" },
};

export function CallStatusBadge({ status }: { status: string }) {
  const style = STATUS_STYLES[status] ?? {
    dot: "bg-muted-foreground",
    text: "text-muted-foreground",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border bg-card px-2 py-0.5 text-xs font-medium",
        style.text,
      )}
    >
      <span className={cn("size-1.5 rounded-full", style.dot)} />
      {status.replace(/_/g, " ")}
    </span>
  );
}

import { cn } from "@/lib/utils";

/** Intelzo logo mark — a rounded tile with a voice-waveform. Pure inline SVG
 * so it needs no asset pipeline and inherits sizing from className. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden="true"
      className={cn("size-7 shrink-0", className)}
    >
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <g
        className="stroke-primary-foreground"
        strokeWidth="2.5"
        strokeLinecap="round"
      >
        <line x1="8" y1="13.5" x2="8" y2="18.5" />
        <line x1="13.3" y1="10" x2="13.3" y2="22" />
        <line x1="18.7" y1="7" x2="18.7" y2="25" />
        <line x1="24" y1="12" x2="24" y2="20" />
      </g>
    </svg>
  );
}

export function BrandWordmark({ className }: { className?: string }) {
  return (
    <span className={cn("font-heading text-[15px] font-semibold tracking-tight", className)}>
      Intelzo
    </span>
  );
}

/** SVG donut gauge — server-renderable. Two semantic directions, since a
 * high percentage means opposite things for the two dashboard metrics that
 * use it: "usage" escalates toward destructive as it climbs (near a limit
 * is bad); "rate" escalates toward success as it climbs (a high success
 * rate is good). */
export function PlanUsageRing({
  pct,
  size = 52,
  variant = "usage",
}: {
  pct: number;
  size?: number;
  variant?: "usage" | "rate";
}) {
  const clamped = Math.min(100, Math.max(0, pct));
  const stroke = 6;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const color =
    variant === "rate"
      ? pct >= 80
        ? "var(--chart-good)"
        : pct >= 50
          ? "var(--warning)"
          : "var(--chart-critical)"
      : pct >= 90
        ? "var(--destructive)"
        : pct >= 75
          ? "var(--warning)"
          : "var(--chart-1)";

  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--muted)"
          strokeWidth={stroke}
        />
        {clamped > 0 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${(clamped / 100) * c} ${c}`}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        )}
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-[11px] font-semibold tabular-nums">
        {Math.round(pct)}%
      </span>
    </div>
  );
}

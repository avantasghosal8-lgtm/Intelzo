"use client";

import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip } from "recharts";

// The dashboard's one real chart: gradient-filled area (not a bare line),
// a faint horizontal grid, and a real hover tooltip — the trend itself is
// the headline here, not a decoration next to the number.
export function Sparkline({ data }: { data: { date: string; value: number }[] }) {
  const last = data.at(-1);
  return (
    <ResponsiveContainer width="100%" height={120}>
      <AreaChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 4 }}>
        <defs>
          <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.32} />
            <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} strokeDasharray="0" stroke="var(--border)" opacity={0.6} />
        <Tooltip
          formatter={(value) => [String(value), "calls"]}
          labelFormatter={(label) => label}
          contentStyle={{
            fontSize: 11,
            borderRadius: 8,
            border: "1px solid var(--border)",
            background: "var(--card)",
            color: "var(--card-foreground)",
          }}
        />
        <Area
          type="monotone"
          dataKey="value"
          stroke="var(--chart-1)"
          strokeWidth={2.5}
          fill="url(#sparkFill)"
          isAnimationActive={false}
          dot={(props) => {
            const isLast = props.payload?.date === last?.date;
            if (!isLast) return <g key={props.key} />;
            return (
              <g key={props.key}>
                <circle cx={props.cx} cy={props.cy} r={8} fill="var(--chart-1)" opacity={0.16} />
                <circle
                  cx={props.cx}
                  cy={props.cy}
                  r={3.5}
                  fill="var(--chart-1)"
                  stroke="var(--card)"
                  strokeWidth={2}
                />
              </g>
            );
          }}
          activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card)" }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

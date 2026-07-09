"use client";

import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

interface Point {
  date: string;
  value: number;
}

// Single-series area chart per the dataviz skill: one sequential hue
// (--chart-1) with a gradient fill and an emphasized endpoint, recessive
// gridlines/axes, real hover tooltip. Each usage metric (calls, minutes,
// STT seconds, TTS chars) gets its own chart rather than one multi-axis
// chart — different units/scales, and a dual-axis chart is the #1 chart
// mistake per the skill's anti-patterns.
export function UsageLineChart({
  data,
  valueLabel,
  formatValue,
  gradientId,
}: {
  data: Point[];
  valueLabel: string;
  formatValue?: (v: number) => string;
  gradientId: string;
}) {
  const last = data.at(-1);
  return (
    <ResponsiveContainer width="100%" height={180}>
      <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.3} />
            <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="var(--border)" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
          tickLine={false}
          axisLine={{ stroke: "var(--border)" }}
          minTickGap={24}
        />
        <YAxis
          tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
          tickLine={false}
          axisLine={false}
          width={40}
        />
        <Tooltip
          formatter={(value) => [
            formatValue ? formatValue(Number(value)) : String(value),
            valueLabel,
          ]}
          contentStyle={{
            fontSize: 12,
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
          strokeWidth={2}
          fill={`url(#${gradientId})`}
          dot={(props) => {
            const isLast = props.payload?.date === last?.date;
            if (!isLast) return <g key={props.key} />;
            return (
              <circle
                key={props.key}
                cx={props.cx}
                cy={props.cy}
                r={3.5}
                fill="var(--chart-1)"
                stroke="var(--card)"
                strokeWidth={2}
              />
            );
          }}
          activeDot={{ r: 4 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

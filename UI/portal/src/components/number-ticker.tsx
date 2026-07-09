"use client";

import { useEffect, useRef, useState } from "react";

import { formatNumber } from "@/lib/format";

// `format` is a preset name, not a function reference — a function prop
// can't cross the Server → Client Component boundary (this page is
// server-rendered), so the formatter itself lives here instead.
const FORMATTERS = {
  plain: (n: number) => String(n),
  indian: formatNumber,
} as const;

/** Counts up from 0 to `value` on mount (~600ms ease-out). SSR renders the
 * final value so no-JS and crawlers see real numbers; the animation only
 * replaces it after hydration. */
export function NumberTicker({
  value,
  format = "plain",
}: {
  value: number;
  format?: keyof typeof FORMATTERS;
}) {
  const [display, setDisplay] = useState(value);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (value === 0) return;
    const t0 = performance.now();
    const duration = 600;
    let raf: number;
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setDisplay(Math.round(value * eased));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    setDisplay(0);
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);

  return <span suppressHydrationWarning>{FORMATTERS[format](display)}</span>;
}

"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

const STEPS = [
  "Paste this snippet just before the closing </body> tag on any page of your site.",
  "A floating voice button appears automatically — no extra markup needed.",
  "Visitors on that page can now talk to your agent in their language.",
];

export function EmbedSnippet({ address }: { address: string }) {
  const [copied, setCopied] = useState(false);
  const base = process.env.NEXT_PUBLIC_EMBED_WIDGET_BASE_URL ?? "http://localhost:3200";
  const snippet = `<script src="${base}/widget.js" data-intelzo-key="${address}"></script>`;

  return (
    <div className="space-y-3 rounded-lg border bg-muted/30 p-3">
      <div className="relative">
        <pre className="overflow-x-auto rounded-md bg-[oklch(0.16_0.012_255)] p-3 pr-11 font-mono text-xs leading-relaxed text-[oklch(0.85_0.01_250)]">
          <code>
            <span className="text-[#e879a8]">&lt;script</span>{" "}
            <span className="text-[#7dc4e4]">src</span>=
            <span className="text-[#8fd19e]">&quot;{base}/widget.js&quot;</span>{" "}
            <span className="text-[#7dc4e4]">data-intelzo-key</span>=
            <span className="text-[#f0b962]">&quot;{address}&quot;</span>
            <span className="text-[#e879a8]">&gt;&lt;/script&gt;</span>
          </code>
        </pre>
        <button
          type="button"
          aria-label="Copy snippet"
          onClick={() => {
            navigator.clipboard.writeText(snippet);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
          className={cn(
            "absolute top-2 right-2 flex size-7 items-center justify-center rounded-md text-white/70 outline-none transition-colors hover:bg-white/10 hover:text-white focus-visible:ring-2 focus-visible:ring-ring",
            copied && "text-success",
          )}
        >
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        </button>
      </div>

      <ol className="space-y-1.5 pl-1">
        {STEPS.map((step, i) => (
          <li key={i} className="flex gap-2 text-xs text-muted-foreground">
            <span className="flex size-4 shrink-0 items-center justify-center rounded-full bg-muted text-[9px] font-semibold">
              {i + 1}
            </span>
            {step}
          </li>
        ))}
      </ol>
    </div>
  );
}

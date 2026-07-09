"use client";

import { ArrowRight, CircleCheck, Rocket, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";

export interface OnboardingStep {
  id: string;
  label: string;
  description: string;
  href: string;
  done: boolean;
}

const DISMISS_KEY = "intelzo:onboarding-dismissed";

/** Activation checklist for fresh tenants — computed from real data by the
 * dashboard, disappears once everything is done (or dismissed). */
export function OnboardingChecklist({ steps }: { steps: OnboardingStep[] }) {
  const [dismissed, setDismissed] = useState(true);

  useEffect(() => {
    setDismissed(localStorage.getItem(DISMISS_KEY) === "1");
  }, []);

  const doneCount = steps.filter((s) => s.done).length;
  if (dismissed || doneCount === steps.length) return null;

  return (
    <div className="relative overflow-hidden rounded-xl border bg-card p-5">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,color-mix(in_oklch,var(--primary),transparent_92%),transparent_60%)]"
      />
      <div className="relative">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
              <Rocket className="size-4.5 text-primary" />
            </div>
            <div>
              <h2 className="text-sm font-semibold">Get your agent live</h2>
              <p className="text-xs text-muted-foreground">
                {doneCount} of {steps.length} steps done
              </p>
            </div>
          </div>
          <Button
            variant="ghost"
            size="icon-xs"
            aria-label="Dismiss checklist"
            className="text-muted-foreground"
            onClick={() => {
              localStorage.setItem(DISMISS_KEY, "1");
              setDismissed(true);
            }}
          >
            <X />
          </Button>
        </div>

        <Progress value={(doneCount / steps.length) * 100} className="mt-3" />

        <ol className="mt-4 grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
          {steps.map((step, i) => (
            <li key={step.id}>
              <Link
                href={step.href}
                className={cn(
                  "group flex items-start gap-2.5 rounded-lg p-2.5 outline-none transition-colors hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring",
                  step.done && "opacity-60",
                )}
              >
                {step.done ? (
                  <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" />
                ) : (
                  <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border text-[9px] font-semibold text-muted-foreground">
                    {i + 1}
                  </span>
                )}
                <span className="min-w-0">
                  <span
                    className={cn(
                      "flex items-center gap-1 text-[13px] font-medium",
                      step.done && "line-through",
                    )}
                  >
                    {step.label}
                    {!step.done && (
                      <ArrowRight className="size-3 opacity-0 transition-opacity group-hover:opacity-100" />
                    )}
                  </span>
                  <span className="block text-xs text-muted-foreground">{step.description}</span>
                </span>
              </Link>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

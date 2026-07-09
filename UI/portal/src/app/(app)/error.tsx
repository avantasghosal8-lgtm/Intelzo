"use client";

import { RotateCcw, TriangleAlert } from "lucide-react";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-[50vh] items-center justify-center">
      <div className="flex max-w-sm flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center">
        <div className="flex size-10 items-center justify-center rounded-full bg-destructive/10">
          <TriangleAlert className="size-5 text-destructive" />
        </div>
        <h2 className="text-base font-semibold">Something went wrong</h2>
        <p className="text-sm text-muted-foreground">
          This page hit an unexpected error. Your data is fine — try reloading it.
          {error.digest && <span className="mt-1 block font-mono text-xs">Ref: {error.digest}</span>}
        </p>
        <Button onClick={reset} size="sm">
          <RotateCcw data-icon="inline-start" /> Try again
        </Button>
      </div>
    </div>
  );
}

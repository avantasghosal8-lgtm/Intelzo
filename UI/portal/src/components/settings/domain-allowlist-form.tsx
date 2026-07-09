"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useTenant, useUpdateTenant } from "@/hooks/use-tenant";

export function DomainAllowlistForm() {
  const { data: tenant, isLoading } = useTenant();
  const updateMutation = useUpdateTenant();
  const [newOrigin, setNewOrigin] = useState("");

  if (isLoading || !tenant) return <Skeleton className="h-32 w-full max-w-md" />;

  async function save(origins: string[]) {
    try {
      await updateMutation.mutateAsync({ embed_allowed_origins: origins });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update");
    }
  }

  return (
    <div className="max-w-md space-y-4">
      <p className="text-sm text-muted-foreground">
        Origins allowed to embed your voice widget. The embed widget won&apos;t connect from any
        other site — this list is empty (deny-everything) until you add at least one origin.
      </p>
      <div className="flex flex-wrap gap-2">
        {tenant.embed_allowed_origins.length === 0 && (
          <span className="text-sm text-muted-foreground">No origins allowed yet.</span>
        )}
        {tenant.embed_allowed_origins.map((origin) => (
          <Badge key={origin} variant="outline" className="gap-1">
            {origin}
            <button
              type="button"
              className="ml-1 text-muted-foreground hover:text-foreground"
              onClick={() => save(tenant.embed_allowed_origins.filter((o) => o !== origin))}
            >
              ×
            </button>
          </Badge>
        ))}
      </div>
      <div className="flex gap-2">
        <Input
          placeholder="https://example.com"
          value={newOrigin}
          onChange={(e) => setNewOrigin(e.target.value)}
        />
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            if (!newOrigin) return;
            save([...tenant.embed_allowed_origins, newOrigin]);
            setNewOrigin("");
          }}
        >
          Add
        </Button>
      </div>
    </div>
  );
}

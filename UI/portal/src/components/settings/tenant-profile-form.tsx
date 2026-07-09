"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useTenant, useUpdateTenant } from "@/hooks/use-tenant";

export function TenantProfileForm() {
  const { data: tenant, isLoading } = useTenant();
  const updateMutation = useUpdateTenant();
  const [name, setName] = useState("");

  useEffect(() => {
    if (tenant) setName(tenant.name);
  }, [tenant]);

  if (isLoading || !tenant) return <Skeleton className="h-40 w-full max-w-md" />;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await updateMutation.mutateAsync({ name });
      toast.success("Profile updated");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update");
    }
  }

  return (
    <form onSubmit={handleSubmit} className="max-w-md space-y-4">
      <div className="space-y-2">
        <Label>Name</Label>
        <Input value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <div className="space-y-2">
        <Label>Slug</Label>
        <Input value={tenant.slug} disabled />
      </div>
      <div className="space-y-2">
        <Label>Status</Label>
        <Input value={tenant.status} disabled />
      </div>
      <Button type="submit" disabled={updateMutation.isPending}>
        Save
      </Button>
    </form>
  );
}

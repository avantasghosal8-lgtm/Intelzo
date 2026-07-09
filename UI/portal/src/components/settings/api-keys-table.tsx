"use client";

import { Check, Copy, KeyRound } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/hooks/use-api-keys";
import { formatDateTime } from "@/lib/format";

function CreateApiKeyDialog() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [plaintext, setPlaintext] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const createMutation = useCreateApiKey();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const created = await createMutation.mutateAsync({ name, scopes: [] });
      setPlaintext(created.key);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create key");
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          setPlaintext(null);
          setName("");
          setCopied(false);
        }
      }}
    >
      <DialogTrigger render={<Button>New API key</Button>} />
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>{plaintext ? "Key created" : "New API key"}</DialogTitle>
        </DialogHeader>
        {plaintext ? (
          <div className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Copy this now — for your security, it won&apos;t be shown again.
            </p>
            <div className="relative">
              <pre className="overflow-x-auto rounded-md border bg-muted p-2.5 pr-10 font-mono text-xs">
                {plaintext}
              </pre>
              <button
                type="button"
                aria-label="Copy key"
                onClick={() => {
                  navigator.clipboard.writeText(plaintext);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                }}
                className="absolute top-1.5 right-1.5 flex size-6 items-center justify-center rounded text-muted-foreground transition-colors hover:bg-background hover:text-foreground"
              >
                {copied ? <Check className="size-3.5 text-success" /> : <Copy className="size-3.5" />}
              </button>
            </div>
            <Button size="sm" className="w-full" onClick={() => setOpen(false)}>
              Done
            </Button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label>Name</Label>
              <Input
                required
                placeholder="e.g. Zapier integration"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <DialogFooter>
              <Button type="submit" disabled={createMutation.isPending}>
                Create
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function ApiKeysTable() {
  const { data: keys, isLoading } = useApiKeys();
  const revokeMutation = useRevokeApiKey();

  if (isLoading || !keys) return <Skeleton className="h-48 w-full" />;

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <CreateApiKeyDialog />
      </div>
      {keys.length === 0 ? (
        <EmptyState
          icon={KeyRound}
          title="No API keys yet"
          description="Create a key to authenticate external integrations against the Intelzo API."
          action={<CreateApiKeyDialog />}
        />
      ) : (
        <div className="rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Key</TableHead>
                <TableHead>Created</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {keys.map((key) => (
                <TableRow key={key.id}>
                  <TableCell className="font-medium">{key.name}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    intz_…{key.key_preview}
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {formatDateTime(key.created_at)}
                  </TableCell>
                  <TableCell>
                    <Badge variant={key.revoked_at ? "outline" : "secondary"} className="text-[11px]">
                      {key.revoked_at ? "Revoked" : "Active"}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right">
                    {!key.revoked_at && (
                      <ConfirmDialog
                        trigger={
                          <Button size="sm" variant="outline">
                            Revoke
                          </Button>
                        }
                        title="Revoke this key?"
                        description={`Any integration using "${key.name}" will stop working immediately. This can't be undone.`}
                        confirmLabel="Revoke"
                        onConfirm={async () => {
                          try {
                            await revokeMutation.mutateAsync(key.id);
                          } catch (err) {
                            toast.error(err instanceof Error ? err.message : "Failed to revoke");
                            throw err;
                          }
                        }}
                      />
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

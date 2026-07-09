"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useMyNumbers } from "@/hooks/use-did-pool";
import type { CallFlow, TelephonyEndpoint, VoiceConfig } from "@/types/api";

interface FormState {
  kind: string;
  address?: string;
  voice_config_id: string;
  call_flow_id: string;
  direction: string;
}

export function EndpointFormDialog({
  existing,
  voiceConfigs,
  callFlows,
  onSubmit,
  trigger,
}: {
  existing?: TelephonyEndpoint;
  voiceConfigs: VoiceConfig[];
  callFlows: CallFlow[];
  onSubmit: (body: FormState) => Promise<unknown>;
  trigger: React.ReactNode;
}) {
  const { data: myNumbers } = useMyNumbers();
  const assignedNumbers = myNumbers?.filter((n) => n.status === "assigned") ?? [];

  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<FormState>(
    existing
      ? {
          kind: existing.kind,
          address: existing.address,
          voice_config_id: existing.voice_config_id,
          call_flow_id: existing.call_flow_id,
          direction: existing.direction,
        }
      : {
          kind: "web_embed",
          voice_config_id: voiceConfigs[0]?.id ?? "",
          call_flow_id: callFlows[0]?.id ?? "",
          direction: "both",
        },
  );
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (form.kind === "pstn_did" && !form.address) {
      toast.error("Pick a phone number first");
      return;
    }
    setSubmitting(true);
    try {
      await onSubmit(form);
      toast.success(existing ? "Endpoint updated" : "Endpoint created");
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={trigger as React.ReactElement} />
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{existing ? "Edit endpoint" : "New endpoint"}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          {!existing && (
            <div className="space-y-2">
              <div className="text-sm font-medium">Kind</div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant={form.kind === "web_embed" ? "default" : "outline"}
                  size="sm"
                  onClick={() => setForm((f) => ({ ...f, kind: "web_embed", address: undefined }))}
                >
                  Web embed
                </Button>
                {assignedNumbers.length > 0 ? (
                  <Button
                    type="button"
                    variant={form.kind === "pstn_did" ? "default" : "outline"}
                    size="sm"
                    onClick={() =>
                      setForm((f) => ({ ...f, kind: "pstn_did", address: assignedNumbers[0]?.number }))
                    }
                  >
                    Phone number
                  </Button>
                ) : (
                  <Tooltip>
                    <TooltipTrigger render={<span />}>
                      <Button type="button" variant="outline" size="sm" disabled>
                        Phone number
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Claim a number in Settings → Phone numbers first</TooltipContent>
                  </Tooltip>
                )}
              </div>
            </div>
          )}

          {!existing && form.kind === "pstn_did" && (
            <div className="space-y-2">
              <div className="text-sm font-medium">Phone number</div>
              <Select
                value={form.address}
                onValueChange={(v) => v && setForm((f) => ({ ...f, address: v }))}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {assignedNumbers.map((n) => (
                    <SelectItem key={n.number} value={n.number}>
                      {n.number}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          <div className="space-y-2">
            <div className="text-sm font-medium">Voice config</div>
            <Select
              value={form.voice_config_id}
              onValueChange={(v) => v && setForm((f) => ({ ...f, voice_config_id: v }))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {voiceConfigs.map((vc) => (
                  <SelectItem key={vc.id} value={vc.id}>
                    {vc.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <div className="text-sm font-medium">Call flow</div>
            <Select
              value={form.call_flow_id}
              onValueChange={(v) => v && setForm((f) => ({ ...f, call_flow_id: v }))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {callFlows.map((cf) => (
                  <SelectItem key={cf.id} value={cf.id}>
                    {cf.name} (v{cf.version}, {cf.status})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <div className="text-sm font-medium">Direction</div>
            <Select
              value={form.direction}
              onValueChange={(v) => v && setForm((f) => ({ ...f, direction: v }))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="both">Both</SelectItem>
                <SelectItem value="inbound">Inbound</SelectItem>
                <SelectItem value="outbound">Outbound</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <DialogFooter>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

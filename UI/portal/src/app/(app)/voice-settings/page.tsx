"use client";

import { AudioLines, Pencil, Star, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { VoiceConfigForm } from "@/components/voice-settings/voice-config-form";
import {
  useCreateVoiceConfig,
  useDeleteVoiceConfig,
  useUpdateVoiceConfig,
  useVoiceConfigs,
} from "@/hooks/use-voice-configs";

const PROVIDER_LABELS: Record<string, string> = {
  sarvam: "Sarvam",
  whisper: "Whisper",
  indic_tts: "Indic TTS",
};

export default function VoiceSettingsPage() {
  const { data, isLoading } = useVoiceConfigs();
  const createMutation = useCreateVoiceConfig();
  const updateMutation = useUpdateVoiceConfig();
  const deleteMutation = useDeleteVoiceConfig();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Voice settings"
        description="Language, speech providers and voice for your agent."
        actions={
          <VoiceConfigForm
            onSubmit={(body) => createMutation.mutateAsync(body)}
            trigger={<Button>New voice config</Button>}
          />
        }
      />

      {isLoading || !data ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-40 w-full" />
          ))}
        </div>
      ) : data.length === 0 ? (
        <EmptyState
          icon={AudioLines}
          title="No voice configs yet"
          description="Create one to choose your agent's language, STT/TTS provider, and voice."
          action={
            <VoiceConfigForm
              onSubmit={(body) => createMutation.mutateAsync(body)}
              trigger={<Button size="sm">New voice config</Button>}
            />
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((vc) => (
            <div key={vc.id} className="flex flex-col rounded-xl border bg-card p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10">
                    <AudioLines className="size-4 text-primary" />
                  </span>
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <h3 className="truncate text-[13px] font-semibold">{vc.name}</h3>
                      {vc.is_default && (
                        <Star className="size-3.5 shrink-0 fill-primary text-primary" />
                      )}
                    </div>
                    <span className="text-xs uppercase tracking-wide text-muted-foreground">
                      {vc.language}
                    </span>
                  </div>
                </div>
              </div>

              <div className="mt-3 flex flex-1 flex-wrap gap-1.5">
                <Badge variant="secondary" className="text-[11px]">
                  STT · {PROVIDER_LABELS[vc.stt_provider] ?? vc.stt_provider}
                </Badge>
                <Badge variant="secondary" className="text-[11px]">
                  TTS · {PROVIDER_LABELS[vc.tts_provider] ?? vc.tts_provider}
                </Badge>
                <Badge variant="secondary" className="text-[11px]">
                  LLM · {PROVIDER_LABELS[vc.llm_provider] ?? vc.llm_provider}
                </Badge>
              </div>

              <div className="mt-4 flex items-center gap-2 border-t pt-3">
                <VoiceConfigForm
                  existing={vc}
                  onSubmit={(body) => updateMutation.mutateAsync({ id: vc.id, body })}
                  trigger={
                    <Button size="sm" variant="outline" className="flex-1">
                      <Pencil data-icon="inline-start" /> Edit
                    </Button>
                  }
                />
                <ConfirmDialog
                  trigger={
                    <Button size="icon-sm" variant="outline" aria-label="Delete voice config">
                      <Trash2 />
                    </Button>
                  }
                  title="Delete this voice config?"
                  description={`"${vc.name}" will be removed. Endpoints using it will need a new config assigned.`}
                  confirmLabel="Delete"
                  onConfirm={async () => {
                    try {
                      await deleteMutation.mutateAsync(vc.id);
                    } catch (err) {
                      toast.error(err instanceof Error ? err.message : "Failed to delete");
                      throw err;
                    }
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

"use client";

import { Check, ChevronDown, Info } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useVoices } from "@/hooks/use-voices";
import { cn } from "@/lib/utils";
import type { VoiceConfig, VoiceConfigInput } from "@/types/api";

const LANGUAGES = [
  { code: "hi-IN", label: "Hindi" },
  { code: "en-IN", label: "English (India)" },
  { code: "bn-IN", label: "Bengali" },
  { code: "gu-IN", label: "Gujarati" },
  { code: "kn-IN", label: "Kannada" },
  { code: "ml-IN", label: "Malayalam" },
  { code: "mr-IN", label: "Marathi" },
  { code: "pa-IN", label: "Punjabi" },
  { code: "ta-IN", label: "Tamil" },
  { code: "te-IN", label: "Telugu" },
];

interface ProviderOption {
  id: string;
  title: string;
  description: string;
  tag: "Hosted API" | "Self-hosted";
}

const STT_OPTIONS: ProviderOption[] = [
  {
    id: "sarvam",
    title: "Sarvam Saarika",
    description: "Best accuracy for Indian languages and code-switching.",
    tag: "Hosted API",
  },
  {
    id: "whisper",
    title: "Whisper",
    description: "Runs on your own hardware — audio never leaves your infra.",
    tag: "Self-hosted",
  },
];

const TTS_OPTIONS: ProviderOption[] = [
  {
    id: "sarvam",
    title: "Sarvam Bulbul",
    description: "Natural Indic voices with expressive prosody.",
    tag: "Hosted API",
  },
  {
    id: "indic_tts",
    title: "Indic TTS (Piper)",
    description: "Self-hosted voices; which voice speaks is fixed by the service.",
    tag: "Self-hosted",
  },
];

const DEFAULT_PARAMS: Record<string, Record<string, unknown>> = {
  sarvam_stt: { model: "saarika:v2.5" },
  whisper_stt: { model: "Systran/faster-whisper-small" },
  sarvam_tts: { model: "bulbul:v2", speaker: "anushka" },
  indic_tts_tts: {},
  sarvam_llm: { model: "sarvam-30b", temperature: 0.4 },
};

function emptyForm(): VoiceConfigInput {
  return {
    name: "",
    language: "hi-IN",
    stt_provider: "sarvam",
    stt_params: DEFAULT_PARAMS.sarvam_stt,
    tts_provider: "sarvam",
    tts_params: DEFAULT_PARAMS.sarvam_tts,
    llm_provider: "sarvam",
    llm_params: DEFAULT_PARAMS.sarvam_llm,
    is_default: false,
  };
}

function ProviderCards({
  options,
  value,
  onChange,
}: {
  options: ProviderOption[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2" role="radiogroup">
      {options.map((opt) => {
        const selected = value === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(opt.id)}
            className={cn(
              "rounded-lg border p-3 text-left outline-none transition-all focus-visible:ring-2 focus-visible:ring-ring",
              selected ? "border-primary bg-primary/5 ring-1 ring-primary/40" : "hover:border-ring/40",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-medium">{opt.title}</span>
              {selected && <Check className="size-3.5 shrink-0 text-primary" />}
            </div>
            <p className="mt-0.5 text-xs leading-snug text-muted-foreground">{opt.description}</p>
            <Badge variant="outline" className="mt-2 text-[10px]">
              {opt.tag}
            </Badge>
          </button>
        );
      })}
    </div>
  );
}

function JsonField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const [invalid, setInvalid] = useState(false);
  return (
    <div className="space-y-1.5">
      <Label className="text-xs">{label}</Label>
      <Textarea
        className={cn("font-mono text-xs", invalid && "border-destructive ring-1 ring-destructive/30")}
        rows={3}
        value={value}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onBlur={() => {
          try {
            JSON.parse(value);
            setInvalid(false);
          } catch {
            setInvalid(true);
          }
        }}
      />
      {invalid && <p className="text-xs text-destructive">Not valid JSON.</p>}
    </div>
  );
}

export function VoiceConfigForm({
  existing,
  onSubmit,
  trigger,
}: {
  existing?: VoiceConfig;
  onSubmit: (body: VoiceConfigInput) => Promise<unknown>;
  trigger: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<VoiceConfigInput>(existing ?? emptyForm());
  const [sttParamsText, setSttParamsText] = useState(JSON.stringify(form.stt_params, null, 2));
  const [ttsParamsText, setTtsParamsText] = useState(JSON.stringify(form.tts_params, null, 2));
  const [llmParamsText, setLlmParamsText] = useState(JSON.stringify(form.llm_params, null, 2));
  const [submitting, setSubmitting] = useState(false);

  const { data: voices } = useVoices(form.tts_provider);
  const selectedSpeaker = (() => {
    try {
      return String((JSON.parse(ttsParamsText) as Record<string, unknown>).speaker ?? "");
    } catch {
      return "";
    }
  })();

  const languageOptions =
    existing && !LANGUAGES.some((l) => l.code === existing.language)
      ? [...LANGUAGES, { code: existing.language, label: existing.language }]
      : LANGUAGES;

  function resetForm() {
    const initial = existing ?? emptyForm();
    setForm(initial);
    setSttParamsText(JSON.stringify(initial.stt_params, null, 2));
    setTtsParamsText(JSON.stringify(initial.tts_params, null, 2));
    setLlmParamsText(JSON.stringify(initial.llm_params, null, 2));
  }

  function pickVoice(voiceId: string) {
    // Only sarvam supports per-request voice selection (`speaker` param);
    // indic_tts's voice is fixed by which Piper model the service runs.
    if (form.tts_provider !== "sarvam") return;
    try {
      const params = JSON.parse(ttsParamsText) as Record<string, unknown>;
      params.speaker = voiceId;
      setTtsParamsText(JSON.stringify(params, null, 2));
    } catch {
      toast.error("Fix the TTS params JSON first");
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    let stt_params, tts_params, llm_params;
    try {
      stt_params = JSON.parse(sttParamsText);
      tts_params = JSON.parse(ttsParamsText);
      llm_params = JSON.parse(llmParamsText);
    } catch {
      toast.error("Provider params must be valid JSON — check the Advanced section");
      return;
    }

    setSubmitting(true);
    try {
      await onSubmit({ ...form, stt_params, tts_params, llm_params });
      toast.success(existing ? "Voice config updated" : "Voice config created");
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) resetForm();
      }}
    >
      <DialogTrigger render={trigger as React.ReactElement} />
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{existing ? "Edit voice config" : "New voice config"}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label>Name</Label>
              <Input
                required
                placeholder="e.g. Hindi receptionist"
                value={form.name}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              />
            </div>
            <div className="space-y-2">
              <Label>Language</Label>
              <Select
                value={form.language}
                onValueChange={(v) => v && setForm((f) => ({ ...f, language: v }))}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {languageOptions.map((l) => (
                    <SelectItem key={l.code} value={l.code}>
                      {l.label}
                      <span className="ml-1 text-xs text-muted-foreground">{l.code}</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-2">
            <Label>Speech-to-text</Label>
            <ProviderCards
              options={STT_OPTIONS}
              value={form.stt_provider}
              onChange={(v) => {
                setForm((f) => ({ ...f, stt_provider: v }));
                setSttParamsText(JSON.stringify(DEFAULT_PARAMS[`${v}_stt`] ?? {}, null, 2));
              }}
            />
          </div>

          <div className="space-y-2">
            <Label>Text-to-speech</Label>
            <ProviderCards
              options={TTS_OPTIONS}
              value={form.tts_provider}
              onChange={(v) => {
                setForm((f) => ({ ...f, tts_provider: v }));
                setTtsParamsText(JSON.stringify(DEFAULT_PARAMS[`${v}_tts`] ?? {}, null, 2));
              }}
            />
          </div>

          {voices && voices.length > 0 && (
            <div className="space-y-2">
              <Label>Voice</Label>
              <div className="space-y-1.5">
                {voices.map((voice) => {
                  const selectable = form.tts_provider === "sarvam";
                  const selected = selectable ? selectedSpeaker === voice.id : true;
                  return (
                    <div
                      key={voice.id}
                      role={selectable ? "radio" : undefined}
                      aria-checked={selectable ? selected : undefined}
                      onClick={() => pickVoice(voice.id)}
                      className={cn(
                        "flex items-center justify-between gap-2 rounded-lg border p-2.5",
                        selectable && "cursor-pointer transition-all hover:border-ring/40",
                        selected && "border-primary bg-primary/5 ring-1 ring-primary/40",
                      )}
                    >
                      <div className="flex items-center gap-2.5">
                        <span className="flex size-7 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">
                          {voice.label.slice(0, 1).toUpperCase()}
                        </span>
                        <div>
                          <div className="text-[13px] font-medium">{voice.label}</div>
                          <div className="text-xs text-muted-foreground">
                            {[voice.language, voice.gender].filter(Boolean).join(" · ") ||
                              "Default voice"}
                          </div>
                        </div>
                      </div>
                      <Tooltip>
                        <TooltipTrigger render={<span />}>
                          <Button type="button" size="xs" variant="outline" disabled>
                            Play
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>
                          No sample audio is bundled yet — coming in a later phase.
                        </TooltipContent>
                      </Tooltip>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex items-start gap-2 rounded-lg border bg-muted/40 p-3">
            <Info className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
            <p className="text-xs leading-relaxed text-muted-foreground">
              <span className="font-medium text-foreground">Language model:</span> Sarvam is the
              only conversation LLM available today — Whisper and Indic TTS handle speech only, so
              there&apos;s no choice to make here yet.
            </p>
          </div>

          <div className="flex items-center justify-between rounded-lg border p-3">
            <div>
              <div className="text-[13px] font-medium">Default config</div>
              <div className="text-xs text-muted-foreground">
                Used by endpoints that don&apos;t pick one explicitly.
              </div>
            </div>
            <Switch
              checked={form.is_default}
              onCheckedChange={(checked) => setForm((f) => ({ ...f, is_default: checked === true }))}
            />
          </div>

          <Accordion>
            <AccordionItem value="advanced" className="border-none">
              <AccordionTrigger className="rounded-lg border px-3 py-2.5 text-[13px] font-medium hover:no-underline [&>svg]:text-muted-foreground">
                <span className="inline-flex items-center gap-1.5">
                  <ChevronDown className="hidden" />
                  Advanced provider params (JSON)
                </span>
              </AccordionTrigger>
              <AccordionContent className="space-y-3 px-1 pt-3">
                <JsonField label="STT params" value={sttParamsText} onChange={setSttParamsText} />
                <JsonField label="TTS params" value={ttsParamsText} onChange={setTtsParamsText} />
                <JsonField label="LLM params" value={llmParamsText} onChange={setLlmParamsText} />
              </AccordionContent>
            </AccordionItem>
          </Accordion>

          <DialogFooter>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Saving…" : existing ? "Save changes" : "Create config"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

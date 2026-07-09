# Intelzo Indic TTS Service

Self-hosted TTS alternate to Sarvam Bulbul (`document/Phases/phase-1-core-voice-agent.md`
§3, §5 task 4). Consumed by `AI/providers`'s `IndicTTS` plugin class via `INDIC_TTS_SERVICE_URL`
(default `http://localhost:8002`).

## What this actually is (deviates from the original plan)

The repo originally named, `AI4Bharat/Indic-TTS`, is frozen 2022-era research code (stale
`torch`/CUDA pin, unmaintained forks of the `TTS`/`Trainer` training libraries, no ready
inference wrapper) — a multi-day undertaking to stand up, not a quick self-host. Evaluated
and rejected in favor of **Piper TTS**, which is specifically built for fast local/CPU
synthesis (verified: ~0.6s to synthesize a full Hindi sentence, CPU-only, no GPU) and ships
its own ready-made HTTP server, so there's no custom FastAPI wrapper to write or maintain —
`AI/providers`'s `IndicTTS` class is a thin adapter over Piper's existing API.

**Licensing note (read before shipping to production):** the `piper-tts` PyPI package is
the `OHF-voice/piper1-gpl` fork, licensed **GPL-3.0-or-later** — not the original MIT
`rhasspy/piper` (which has no convenient PyPI package). This service runs it as an isolated
backend microservice, called over HTTP from `AI/providers`, not linked into our codebase —
the standard pattern for keeping GPL copyleft from spreading to proprietary calling code.
Still, it's a GPL dependency in a paid product's stack and deserves explicit legal
sign-off before production use, not just an engineering assumption. Tracked in `TODO.md`
at the repo root.

Coverage: **Hindi only** (voice `hi_IN-pratham-medium`, single speaker). No Tamil voice
exists for Piper at usable quality — Tamil-language tenants stay on Sarvam TTS; that's a
per-tenant config choice already, no code changes needed.

## Setup

```bash
cd AI/services/indic-tts
uv sync
uv run python -m piper.download_voices hi_IN-pratham-medium --data-dir ./models --download-dir ./models
uv run python -m piper.http_server --host 127.0.0.1 --port 8002 --model hi_IN-pratham-medium --data-dir ./models
```

`models/` (the downloaded `.onnx` + `.onnx.json`, ~63MB) is gitignored — re-run the
download step on a fresh checkout rather than committing model weights.

## API

`POST /` — `{"text": "...", "speaker": "<optional>"}` → `audio/wav` bytes (22.05kHz mono).
Not the `POST /synthesize` shape sketched in the original phase-1 doc — this is Piper's
own built-in endpoint, and `AI/providers`'s `IndicTTS` class targets it directly rather
than adding a redundant proxy layer.

`GET /voices` — lists loaded voice(s) and their config (sample rate, speaker map, etc).

## Verified (2026-07-03)

- Raw `POST /` round trip: 205KB WAV, 0.64s wall time, for a ~70-character Hindi sentence.
- Content sanity check: fed the synthesized audio into Sarvam STT — transcript matched the
  input almost exactly (only a comma-vs-exclamation-mark difference), confirming genuine
  intelligible speech, not just "some bytes returned."
- Full pipeline: `intelzo_providers.build_pipeline()` with `tts.provider="indic_tts"`
  correctly returns a working `IndicTTS` instance that synthesizes real audio through the
  same `AgentSession`-compatible interface as the Sarvam and whisper providers.

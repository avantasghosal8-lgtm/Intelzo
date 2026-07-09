# Phase 1 — Core Voice Agent (LiveKit + pluggable STT/LLM/TTS)

**Owner:** Voice-agent engineer + Infra/DevOps
**Duration:** 3–4 weeks
**Depends on:** nothing (first phase)

---

## 1. Objective

Get a **single-tenant voice agent** conversing over LiveKit rooms in AWS ap-south-1,
with the STT → LLM → TTS pipeline **pluggable by provider**:

- **Sarvam** STT / LLM / TTS as primary (pay-per-use HTTP APIs).
- **faster-whisper-server** (self-hosted, in-VPC) as alternate STT.
- **AI4Bharat Indic-TTS** (self-hosted) as alternate TTS for selected languages.

The agent already calls `GET /runtime-config` at call start — in this phase that
endpoint is a **stub returning static JSON**; Phase 2 makes it real. This is the
"single agent, dynamic per-call config" pattern recommended for multi-tenant PSTN
agents in LiveKit community discussions.

**Deliverable (from Req.txt):** one working voice agent that converses via LiveKit
rooms, with external STT/TTS/LLM hooked by HTTP.

---

## 2. Scope

In scope:
- Self-hosted LiveKit server in ap-south-1 (WebRTC now; SIP ports opened but unused until Phase 4).
- Fork of `agent-starter-python` with our provider plugins.
- `libs/intelzo-providers` package: Sarvam clients + provider interfaces.
- Deployment of one faster-whisper server and one Indic-TTS inference service in-VPC.
- Latency measurement harness.

Out of scope: multi-tenancy, auth, portal, telephony, billing (later phases).

---

## 3. Architecture

```
Browser test page (LiveKit sandbox / agents playground)
        │ WebRTC
        ▼
LiveKit Server (self-hosted, ap-south-1)
        │ agent dispatch (job on room create)
        ▼
Voice Agent Service (Python worker, livekit/agents)
   1. on job: GET /runtime-config?tenant_id=...&entry_point=...   (stub in Phase 1)
   2. build AgentSession with providers named in the config:
        STT: SarvamSTT | WhisperSTT(faster-whisper-server)
        LLM: SarvamLLM (OpenAI-compatible chat) | any OpenAI-compatible endpoint
        TTS: SarvamTTS (Bulbul v2/v3) | IndicTTS (AI4Bharat)
   3. run the voice loop with turn detection + background voice cancellation
      (kept from agent-starter-python)
```

### Repos: keep / replace

**[`livekit-examples/agent-starter-python`](https://github.com/livekit-examples/agent-starter-python)** — fork into `agent/`.

| Keep as-is | Replace / add |
|---|---|
| `AgentSession` wiring, worker entrypoint, job lifecycle | Example providers (OpenAI LLM, AssemblyAI/Deepgram STT, Cartesia TTS) → our plugins |
| Turn detector plugin + endpointing settings | Add runtime-config fetch before session build |
| Background voice cancellation (BVC) | Add per-call `CallContext` (tenant_id, endpoint_id, call_id) threaded through logging |
| Logging + metrics emission | Extend metrics with provider latency histograms |
| Dockerfile, `taskfile`, eval scaffolding | CI pushes to our ECR |

**[`livekit/livekit`](https://github.com/livekit/livekit)** — deployed unmodified via Helm
chart on EKS (or a single EC2 instance for week 1; move to EKS before phase exit).

**[`etalab-ia/faster-whisper-server`](https://github.com/etalab-ia/faster-whisper-server)** —
deployed unmodified in-VPC (GPU node, `g4dn.xlarge` or CPU `c7i` with `small`/`medium`
models for Hindi/English). We consume its **OpenAI-compatible** `/v1/audio/transcriptions`
API, which means our `WhisperSTT` plugin is just the OpenAI STT plugin pointed at an
internal base URL. If we need queued batch jobs later (voicemail, recordings), evaluate
[`nirnaim/faster-whisper-server`](https://github.com/nirnaim/faster-whisper-server)
(FastAPI + Celery/Redis) — not needed for the realtime path.

**[`AI4Bharat/Indic-TTS`](https://github.com/AI4Bharat/Indic-TTS)** — we take the released
FastPitch + HiFi-GAN checkpoints for 2 launch languages (e.g. Hindi, Tamil) and wrap
them in a small FastAPI service (`services/indic-tts/`) exposing:

```
POST /synthesize  { "text": str, "language": "hi", "speaker": "female" }
  → audio/wav (16 kHz PCM), chunked transfer for streaming
```

---

## 4. Provider abstraction (the contract every later phase relies on)

`libs/intelzo-providers/` — used by both agent and backend:

```python
class STTProvider(Protocol):
    async def stream(self, audio: AsyncIterator[AudioFrame], *, language: str) -> AsyncIterator[STTEvent]: ...
    # STTEvent: interim/final transcript + audio_seconds consumed (for metering)

class TTSProvider(Protocol):
    async def synthesize(self, text: str, *, language: str, voice_id: str) -> AsyncIterator[AudioFrame]: ...
    # implementation reports characters_billed per request

class LLMProvider(Protocol):
    async def chat(self, messages: list[Message], *, tools: list[Tool] | None) -> AsyncIterator[LLMChunk]: ...

def build_pipeline(cfg: RuntimeConfig) -> tuple[STTProvider, LLMProvider, TTSProvider]:
    stt = {"sarvam": SarvamSTT, "whisper": WhisperSTT}[cfg.stt.provider](**cfg.stt.params)
    tts = {"sarvam": SarvamTTS, "indic_tts": IndicTTS}[cfg.tts.provider](**cfg.tts.params)
    llm = {"sarvam": SarvamLLM, "openai_compat": OpenAICompatLLM}[cfg.llm.provider](**cfg.llm.params)
    return stt, llm, tts
```

Concrete implementations in this phase:

| Class | Backed by | Notes |
|---|---|---|
| `SarvamSTT` | Sarvam STT streaming API (₹30/h, per-second billing) | emit `audio_seconds` on every final |
| `WhisperSTT` | in-VPC `etalab-ia/faster-whisper-server` (OpenAI-compatible, streaming SSE) | zero marginal cost; VAD-chunked |
| `SarvamTTS` | Bulbul v2/v3 streaming (₹15–30 per 10k chars, 11 languages) | emit `characters_billed` |
| `IndicTTS` | our `services/indic-tts` wrapper | 13 Indic languages available in the repo's releases |
| `SarvamLLM` | Sarvam chat completions (OpenAI-compatible) | function-calling for flow steps (Phase 2+) |

Each provider implementation wraps its HTTP calls in a `UsageRecorder` callback
(no-op in Phase 1; wired to the backend in Phase 2/5).

### RuntimeConfig shape (fixed now, served for real in Phase 2)

```json
{
  "tenant_id": "t_demo",
  "endpoint_id": "web_default",
  "language": "hi-IN",
  "stt":  { "provider": "sarvam",   "params": { "model": "saarika:v2" } },
  "llm":  { "provider": "sarvam",   "params": { "model": "sarvam-30b", "temperature": 0.4 } },
  "tts":  { "provider": "sarvam",   "params": { "voice_id": "anushka", "model": "bulbul:v2" } },
  "flow": { "type": "prompt", "system_prompt": "You are the receptionist for ...", "greeting": "नमस्ते! ..." }
}
```

---

## 5. Technical tasks

### Infra (week 1)

> **Deferred 2026-07-03 (user decision):** tasks 1–2 (AWS/Terraform, EKS, self-hosted
> LiveKit) are on hold — the user will set these up later. Not blocking: local Docker
> stood in for both self-hosted services needed for provider development (whisper: see
> task 3 below; LiveKit itself hasn't been needed yet since `console` mode and the
> `AgentSession`-level tests exercise the pipeline without a room/media server).

1. ~~Terraform: VPC, EKS cluster (or interim EC2), ECR repos, S3 bucket, security groups.~~ **Deferred.**
2. ~~Deploy LiveKit server (Helm): TURN/TLS certs, API key/secret in AWS Secrets Manager,
   ports for WebRTC; pre-open SIP signalling ports (5060/udp, RTP range) for Phase 4.~~ **Deferred.**
3. Deploy `faster-whisper-server` — **done locally via Docker**, see
   `AI/services/whisper/docker-compose.yml` (note: the originally-named
   `etalab-ia/faster-whisper-server` repo no longer exists; using the still-published
   `fedirz/faster-whisper-server` image it was forked from — see `AI/providers/pipeline.py`
   docstring). AWS deployment of this deferred along with tasks 1–2.
4. Stand up `services/indic-tts` — **done locally**, but not with AI4Bharat checkpoints:
   that repo turned out to be frozen 2022-era research code with no ready inference
   wrapper (2-4 day undertaking, evaluated and rejected). Used **Piper TTS** instead —
   fast, genuinely CPU-friendly, ships its own HTTP server. **Hindi only** (voice
   `hi_IN-pratham-medium`); no usable Tamil voice exists for Piper, so Tamil-language
   tenants stay on Sarvam TTS (a per-tenant config choice, no code changes needed). See
   `AI/services/indic-tts/README.md` for the full evaluation and a licensing note (the
   `piper-tts` package is GPL-3.0 — tracked in `TODO.md` for legal review before
   production). AWS deployment of this deferred along with tasks 1–2.

### Agent (weeks 1–3)
5. Fork `agent-starter-python` → `agent/`; strip example providers; boot against our LiveKit.
6. Implement `libs/intelzo-providers` interfaces + the five concrete classes above.
7. Add startup hook: fetch `GET {BACKEND_URL}/runtime-config` (stub server in `backend/`
   returning the JSON above), build pipeline via `build_pipeline(cfg)`.
8. Keep turn detection + BVC from the starter; tune endpointing for Hindi/Tamil speech.
9. Structured logging: every log line carries `call_id`, `tenant_id`, provider timings.

### Validation harness (week 3–4)
10. Latency probes: measure `user_speech_end → first_agent_audio` per turn; log
    histogram split by provider combination.
11. Scripted conversation tests using the starter repo's eval scaffolding.

---

## 6. Testing & validation

| Test | Pass criteria |
|---|---|
| Web call via LiveKit Agents Playground, Sarvam pipeline, Hindi | 5-turn conversation, no dropped turns |
| Same call with `stt.provider=whisper` | transcripts within 10% WER of Sarvam on test set |
| Same call with `tts.provider=indic_tts` | intelligible audio, first-audio latency < 800 ms |
| Turn latency (Sarvam full stack) | p50 < 1.5 s, p95 < 2.5 s |
| Provider failure (kill whisper pod mid-call) | agent logs error, responds with fallback phrase, call survives |
| Docker image | agent runs from image with only env vars (12-factor) |

> **⚠️ RISK — measured 2026-07-03, budget not met.** Ran `AI/agent/scripts/latency_probe.py`
> (8 trials, live Sarvam APIs, `sarvam-30b`): STT `recognize()` p50 0.29s and TTS
> time-to-first-audio p50 0.76s are both healthy, but **LLM time-to-first-token p50 was
> 5.24s** (mean 5.61s, max 8.49s; one instrumented single-call trace hit 10.9s before the
> first content chunk). Combined turn latency p50 6.34s / p95 10.47s — roughly **4x over**
> the p50 < 1.5s / p95 < 2.5s budget, entirely attributable to the LLM leg. Verified this
> isn't a measurement bug (chunk-by-chunk trace confirms the delay is before the first
> token, not a token-detection issue — once it starts, the rest streams in <150ms).
> **Follow-up investigation, same day.** Tested the two most obvious levers, both live,
> both bounded single trials to isolate cause from noise:
> - `sarvam-105b` instead of `sarvam-30b` (with `reasoning_effort="low"`): **10.54s** TTFT
>   — bigger model is not faster; ruled out "wrong model size" as the fix.
> - `reasoning_effort` param: confirmed real (Sarvam's API validates it), but **only
>   accepts `low`/`medium`/`high`** — `none`/`minimal` are rejected with HTTP 400, so
>   reasoning cannot be fully disabled via this param. `sarvam-30b` + `reasoning_effort="low"`
>   measured **7.28s** TTFT — same ballpark as the unset-param baseline (which itself
>   ranged 5.6s–13s across separate runs, i.e. high variance, not a fixed number).
> - **Conclusion: neither model choice nor `reasoning_effort` fixes this.** The delay
>   looks like inherent latency in Sarvam's `/v1/chat/completions` endpoint itself —
>   Sarvam STT and TTS calls from the same environment are consistently sub-1s, so this
>   isn't a general network/API issue on our end, it's specific to chat completions.
> - **Not further root-caused from the client side** — remaining options, needs a
>   decision: (a) ask Sarvam directly about TTFT on `sarvam-30b`/`105b`, (b) swap the LLM
>   leg to a different provider while keeping Sarvam STT/TTS (the pluggable architecture
>   already supports this — `LLMProvider` is independent of STT/TTS choice), (c)
>   architecturally mask it — `preemptive_generation=True` is already enabled in
>   `agent.py`, and a spoken filler ("let me check...") is a common voice-UX pattern for
>   exactly this kind of backend latency, though that's a band-aid, not a fix. Still
>   blocks the Phase 1 exit criterion below.

## 7. Deployment & rollout

- Environments: `dev` only in this phase (single EKS namespace).
- CI: GitHub Actions — lint, unit tests (provider mocks), build/push image to ECR.
- Rollout: manual `helm upgrade`; agent workers register with LiveKit for automatic job dispatch.
- Exit criteria: demo call end-to-end in Hindi and English on Sarvam stack + one call
  each on whisper and Indic-TTS alternates, latency budget met.

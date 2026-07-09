# Runbook: Sarvam / Plivo outage

Phase 6 (`document/Phases/phase-6-observability-security-and-scale.md` §4).
This repo has exactly two external vendor dependencies on the live-call
path: Sarvam (STT/LLM/TTS) and Plivo (PSTN/SMS/WhatsApp). Whisper and
indic_tts are self-hosted fallbacks already wired into the provider-choice
system, not a Sarvam outage mitigation on their own (a tenant has to already
be configured to use them).

## How to tell

- **Sarvam down/degraded:** `AI/agent`'s `intelzo-agent` job logs
  (`ctx.log_context_fields`, see `AI/agent/src/agent.py:244`) will show
  STT/LLM/TTS call failures with `tenant_id`/`endpoint_id`/`call_id`
  attached. With the observability stack up
  (`infra/observability/docker-compose.yml`), the `llm`/`stt`/`tts` spans
  emitted by `intelzo_providers.tracing` (Grafana → Tempo, or the
  "Provider latency comparison" dashboard) will show a spike in
  error/duration for `provider="sarvam"` specifically.
- **Plivo down/degraded:** `POST /outbound-calls` (`Backend/api/app/routers/telephony.py`)
  returns whatever error `plivo_client.place_call()` surfaces; inbound calls
  simply stop arriving at `AI/services/telephony-gateway`'s `/plivo/answer`
  webhook (check Plivo's own status page/console first — this is the one
  failure mode this repo can't detect from the inside, since no call ever
  reaches us to fail).
- **Backend/api's `/metrics`** (`http_request_duration_seconds`) will show
  elevated latency/5xx on `/runtime-config` if Sarvam-backed features
  (Flow Studio's LLM-composed text simulator, Knowledge Base's `/kb/ask`)
  are also affected — those call Sarvam directly from Backend/api, not just
  from `AI/agent`.

## Mitigation

1. **Confirm it's actually the vendor, not us** — check Sarvam's/Plivo's own
   status page first. A misconfigured/rotated `sarvam_api_key` or
   `plivo_auth_token` (`Backend/api/app/settings.py`,
   `AI/agent/.env.local`) looks identical to a real outage from the inside;
   rule that out before escalating to the vendor.
2. **Sarvam LLM specifically:** this repo already has a live, unresolved
   latency issue with Sarvam's LLM (4-13s time-to-first-token, see
   HANDOVER.md §4 and `document/Phases/phase-1-core-voice-agent.md` §6) —
   don't confuse a *slow* Sarvam with a *down* Sarvam; the tracing spans'
   `ttft_s` attribute on `llm` spans is the number that actually
   distinguishes the two.
3. **No automatic failover exists.** Swapping a tenant to whisper (STT) or
   indic_tts (TTS) requires editing that tenant's `voice_configs` row
   (`stt_provider`/`tts_provider`) via `PATCH /voice-configs/{id}` — this is
   a manual, per-tenant action today, not an automated fallback. There is no
   LLM alternative wired in at all (`intelzo_providers/pipeline.py`'s
   `_build_llm` only knows `sarvam`) — a Sarvam LLM outage has no mitigation
   except waiting it out or the business decision flagged in HANDOVER.md §4
   (swap LLM provider while keeping Sarvam STT/TTS).
4. **Plivo outage:** no second telephony trunk exists (Exotel is the
   documented candidate, not built — see
   `document/Phases/phase-4-telephony-and-sip.md`'s status note). Inbound
   PSTN calls simply fail to connect until Plivo recovers; the web-embed
   path (`UI/embed`) is unaffected since it doesn't go through Plivo at all.
5. **Communicate:** if there's a tenant-facing status page or Connectors-based
   alert (Phase 3.4) configured, use it — there's no automatic
   "Sarvam is down" notification to tenants built into this stack.

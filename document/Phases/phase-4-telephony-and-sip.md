# Phase 4 — Telephony: PSTN Calls, SMS & WhatsApp (Indian market)

**Owner:** Infra/DevOps + voice-agent engineer
**Duration:** 2–3 weeks engineering (plus provider onboarding lead time — start paperwork
immediately; DLT registration is multi-week)
**Depends on:** Phase 2 (endpoint mapping in DB), Phase 3.4 (connector framework for
SMS/WhatsApp channel reuse)
**Revised:** 2026-07-04 after provider research (see §2) — supersedes the original
SIP-first draft. The original SIP/`livekit-sip` design is retained as Mode B (§4.2),
the scale path, not the v1 path.

---

## 1. Objective

Connect **Indian phone numbers (DIDs)** to our agents so tenants receive and place
real PSTN calls, and give tenants **SMS + WhatsApp from the same provider account**
so one onboarding covers all three channels. Every inbound call lands with
`tenant_id`/`endpoint_id` resolved from the dialed number; the agent answers with that
tenant's config. Outbound (click-to-call / campaigns) reuses the same mapping.

---

## 2. Provider decision (researched 2026-07-04)

The question that actually decides this phase: **can the provider hand us the caller's
raw audio in real time so *our* agent can run STT→LLM→TTS?** We are the voicebot — a
provider that only runs calls on its own platform and sends us webhooks is unusable as
the media layer, no matter the price.

| Provider | Raw-audio access for our bot | Voice + SMS + WhatsApp in one account | Verdict |
|---|---|---|---|
| **MyOperator** | ✗ None documented — REST APIs (click-to-call, IVR campaigns, logs) + webhooks only; calls run on *their* platform. Their "AI Voicebot" is their own competing product. | Calls + WhatsApp yes, but as their SaaS, not as developer media APIs | **Rejected.** Closed SaaS aimed at SMBs using MyOperator's UI. Cheaper headline (₹2,500/mo entry) buys seats on their app, not media access for ours — and published analyses flag heavy add-on costs (onboarding fee, per-user dialer, etc.). Architecturally a competitor, not a substrate. |
| **Plivo** | ✓ **Bidirectional Audio Streaming** over WebSocket, documented specifically for AI voice agents (`bidirectional="true"`, `keepCallAlive="true"`): native μ-law 8 kHz (no transcode step), start/media/stop event stream, published integration guides + a maintained Pipecat integration | ✓ India DIDs (080/022 fixed-line series) rentable **directly in console** with automated activation after one-time KYC/GST/DoT compliance; SMS with DLT; **WhatsApp Business API** at Meta's official rates + a pay-as-you-go platform fee; INR billing via their Indian entity | **Selected for v1.** All three channels verified, **public rate cards for voice, SMS and WhatsApp India** (the budgeting transparency Exotel lacks), fastest DID provisioning of the set (24–48 h), and the most developer-first API/docs culture — which matters, because we're integrating at the raw-audio level, not buying a UI. |
| **Exotel** | ✓ **AgentStream / Voicebot applet** — bidirectional WebSocket streaming built exactly for bring-your-own-bot: 8 kHz 16-bit mono PCM, base64 frames over WSS, DTMF + call-control events, ~300 ms platform latency | ✓ Voice APIs + SMS (DLT-compliant) + **official WhatsApp BSP** (incl. a WhatsApp Business *Calling* API in beta) | **Alternate / second trunk.** Architecturally equivalent for our gateway; stronger India-market hand-holding (DLT paperwork, account management) and the WhatsApp *Calling* beta are its edges. Quote-based pricing (no public rate card) is the drawback that cost it the primary slot. |
| **Airtel IQ / direct Jio–Airtel SIP** | ✓ via real SIP trunks (carrier) | ✓ Airtel IQ bundles voice/SMS/WhatsApp | **Scale path (Mode B).** 2026 market benchmarks put direct-carrier SIP economics ahead of aggregators from roughly 20 lakh min/month; below that the integration+ops cost outweighs the per-minute saving. |
| **Twilio** | ✓ Media Streams | ✓ | Regulatory friction for India domestic voice; per-minute cost highest of the set. Not for the India-first product. |

**On cost:** the original "Exotel might be costly" concern is resolved structurally
rather than by negotiation — Plivo publishes its India voice/SMS/WhatsApp rates
(rate-card pages, INR billing), so we can budget end-to-end without a sales cycle.
2026 market benchmarks for aggregator voice are ₹0.40–0.90/min inbound on a normal
DID and ₹0.80–1.80/min outbound to mobile at contract volume; Plivo's published rates
should be sanity-checked against these when the account is opened. Still worth
collecting Exotel's written quote in parallel (§7) — it's the negotiation lever and
the second-trunk candidate.

**Plivo prerequisites to start immediately (§7 task 1):** Indian registered entity
KYC — Certificate of Incorporation + GST — filed once in the Plivo console; all
India numbers auto-activate after approval. Outbound calls must present a
Plivo-rented Indian number as caller-ID (fits our pool design in §3 as-is).

## 3. Number strategy — platform pool, dedicated assignment

Tenants should not each run a weeks-long provider onboarding to get a number. Instead:

- **The platform owns a pool of DIDs** bought in batches from the provider under our
  account. Unassigned numbers sit in the pool; assigning one to a tenant is a DB
  update (`telephony_endpoints` row with `kind='pstn_did'`, `address=<E.164>`) —
  onboarding drops from weeks to seconds. `telephony_endpoints.address` as the routing
  key (Phase 2 design) already supports this unchanged; the pool is simply the set of
  platform-owned numbers with no tenant row yet (tracked in a small `did_pool` table:
  number, provider, monthly_cost, status `available|assigned|cooling_off`).
- **Assignment is exclusive while leased.** A number released by a churned tenant goes
  through a cooling-off period (≥ 30 days) before reuse, so their old customers don't
  reach an unrelated business.
- **Why numbers can't be truly *shared* across businesses per channel:**
  - *Inbound voice:* technically possible ("press 1 for clinic A…") but it destroys
    the product promise — the agent must answer **as the business**. Not offered.
  - *WhatsApp:* impossible by platform rule — Meta binds each phone number to exactly
    one WhatsApp Business Account and display name.
  - *SMS (India):* DLT registration binds sender headers to a specific legal entity;
    a shared header across tenants is non-compliant for anything beyond our own
    platform notifications.
  - The one legitimate shared-pool use: **outbound campaign caller-ID** where the
    identity is carried by the call content, not the number. Deferred until campaigns
    exist (Phase 5+); callbacks to pool numbers would need a "which business called
    you" IVR, which is exactly the UX we reject for inbound.

## 4. Architecture

### 4.1 Mode A (v1, this phase): Plivo Audio Streaming ↔ WebSocket gateway

No SIP infrastructure, no static IPs, no NLB — the audio arrives over an *outbound*
WSS connection from the provider to a public HTTPS endpoint we host.

```
Caller dials +91-80-4xxxxxxx (tenant DID, Plivo)
        │  Plivo answer flow: <Stream bidirectional="true" keepCallAlive="true">
        ▼
wss://gateway.intelzo.in/plivo   (new service: AI/services/telephony-gateway)
        │  provider events: start (call UUID, from, to) → media (base64 μ-law
        │  8 kHz) ⇄ media back / clear → stop
        ▼
gateway resolves To-number → GET /runtime-config?entry_point=+91804xxxxxxx
        → creates LiveKit room "pstn-<call_uuid>", joins as bridge participant,
          pumps μ-law/PCM 8k ⇄ Opus 48k both ways (transcode+resample in gateway)
        ▼
Voice Agent (unchanged LiveKit Agents worker) dispatched on room creation
        → answers with tenant greeting, runs STT→LLM→TTS loop
```

- **The DID stays the tenant routing key** — same `telephony_endpoints` resolution as
  the web-embed path; the gateway is dumb plumbing plus transcoding.
- **Provider adapter seam:** Plivo's and Exotel's streaming protocols are structurally
  near-identical (WSS + base64 8 kHz audio + start/media/dtmf/stop JSON events, minor
  schema and codec differences — Plivo native μ-law, Exotel 16-bit PCM in 320-byte
  multiples). The gateway isolates this in one `ProviderEvents` adapter per vendor —
  same pattern as Phase 3.4's connector adapters — so adding Exotel as second trunk
  is an adapter file, not a rework.
- The gateway also translates **DTMF events** (sent as WebSocket events, not in-band)
  and **hangup** (stop event → close room; agent-side end → close WSS).
- Outbound: backend `POST /outbound-calls` → Plivo outbound call API places the call
  with the tenant's DID as caller-ID (a Plivo India regulatory requirement anyway)
  answered into the same Stream flow → media hits the same gateway with the room
  pre-created (tenant known a priori).
- **Trade-off accepted:** media transits the aggregator at per-minute rates and we
  depend on their streaming feature set. Right trade at launch volume; the exit is
  Mode B, not a rewrite (the agent never knows which mode fed the room).

### 4.2 Mode B (scale path, deferred): SIP trunk + `livekit-sip`

The original Phase 4 design, kept verbatim as the documented migration path once
volume justifies carrier-direct economics (~20L+ min/month) or if the aggregator
becomes a bottleneck: provider SIP trunk (Airtel/Jio/Tata direct, or aggregator SIP) →
self-hosted `livekit-sip` beside the LiveKit server (SIP 5060/5061 + RTP range via NLB
with static IPs, source-IP allowlisting) → wildcard dispatch rule → same
`pstn-<uuid>` rooms with the same metadata. Agent and backend are untouched by the
switch; only the media on-ramp changes.

## 5. SMS & WhatsApp on the same account (feeds Phase 3.4 connectors)

Phase 3.4 shipped the connector framework with Twilio SMS and Meta-direct WhatsApp
adapters. This phase adds **`plivo` as a provider** in both adapters so a tenant
onboarded for voice gets messaging with zero extra vendor relationships:

- **SMS:** Plivo SMS API (single/bulk, DLT-aware, delivery callbacks; API shape is
  Twilio-like, so the adapter closely mirrors the existing Twilio one). Tenant still
  needs their own DLT entity + header registration (legal requirement, provider
  assists) — the platform cannot pool this (§3).
- **WhatsApp:** Plivo's WhatsApp Business API — Meta's official conversation rates
  plus a pay-as-you-go platform fee (published for India), WABA onboarding and
  template management through their console/API; number-per-tenant from our DID pool
  or a tenant-provided number. Exotel's WhatsApp Business **Calling** API (beta) is
  the ecosystem watch-item that would eventually let the voice agent answer WhatsApp
  voice calls — tracked, not built, and a point for Exotel if it ships broadly.

## 6. Compliance & media specifics

- **DLT** (outbound SMS + voice campaigns): register platform entity now; per-tenant
  entity/header/template registration is part of tenant messaging onboarding. Inbound
  answering has no DLT burden.
- **TRAI/NCPR:** DND scrubbing for outbound campaign calls (provider-side where
  offered); log consent basis per callee.
- **Recording announcement** ("this call may be recorded") configurable per tenant
  flow — legal requirement for many tenant industries.
- **Audio:** PSTN is 8 kHz narrowband. Verify STT accuracy on 8 kHz telephone speech —
  Sarvam `saarika` is built for telephony audio; test faster-whisper `medium` as the
  alternate. Gateway transcodes μ-law ⇄ linear and resamples 8k ⇄ 48k Opus. Provider
  chunk constraints live in the provider adapter (e.g. Exotel documents 320-byte
  multiples; verify Plivo's equivalent from their stream docs during integration).
- **Recordings:** v1 records via the provider's native call recording + API fetch
  → push into our object storage under `recordings/{tenant_id}/{call_id}.ogg`,
  `calls.recording_s3_key` set as in Phase 3. (LiveKit Egress becomes the recorder in
  Mode B.)

## 7. Technical tasks

1. **Account + compliance (start now, longest pole):** open the Plivo account, file
   the one-time India KYC (Certificate of Incorporation + GST) in their console, rent
   2 test DIDs (auto-activate on approval), sanity-check their published India rates
   against the §2 benchmarks; platform DLT registration kickoff; collect Exotel's
   written quote in parallel as the negotiation lever / second-trunk candidate.
2. **`AI/services/telephony-gateway`** (new, self-hosted): WSS endpoint per provider
   route (`/plivo` first), `ProviderEvents` adapter seam (§4.1), event-state machine
   (start/media/DTMF/stop/clear), entry-point → runtime-config resolution, LiveKit
   room bridge with transcode+resample, structured logs with
   `call_uuid`/`call_id`/`tenant_id`.
3. **Agent:** accept `entry_point` from room metadata for `pstn-` rooms (tiny change —
   Phase 2 resolution path already does the rest); DTMF event handling in flows;
   hangup propagation.
4. **Backend:** `POST /outbound-calls` + `GET /outbound-calls/{id}` (status:
   queued|ringing|answered|completed|failed), per-tenant concurrent-outbound cap
   (plan-limit hook for Phase 5); `did_pool` table + admin assign/release flow +
   Settings → "Phone numbers" portal tab.
5. **Connectors:** `plivo` provider in the SMS adapter (mirrors the Twilio one);
   Plivo path in the WhatsApp adapter (Phase 3.4 framework, new provider entries
   only).
6. **Recording fetch pipeline** → object storage → existing portal player.
7. **Load/soak:** 10 concurrent PSTN calls sustained 10 min through the gateway.

## 8. Testing & validation

| Test | Pass criteria |
|---|---|
| Inbound to tenant A DID / tenant B DID | each greeted with own greeting, own language; rows attributed to right tenant |
| Unknown DID (no endpoint row) | polite reject + hangup; alert logged |
| Caller hangs up mid-turn | Stop event closes room; call row correct duration; no orphan rooms/agent jobs |
| DTMF "0" with handoff configured | transfer to tenant's human number completes (provider transfer leg) |
| Outbound API call | callee rings, agent speaks on answer, status transitions correct |
| Gateway resilience | WSS drop mid-call → call row closed `failed`, no zombie bridge; provider reconnect/retry semantics handled per adapter |
| Audio quality | round-trip latency < 500 ms including gateway hop; MOS spot-check ≥ 3.5; no chunk-size jitter artifacts |
| Turn latency on PSTN | p95 < 2.5 s (same budget as web; LLM TTFT risk from Phase 1 §6 applies here too) |
| SMS + WhatsApp via Plivo connector | test sends land; delivery callbacks recorded on `action_runs` |
| 10-call soak | zero drops; gateway CPU/memory headroom recorded for Phase 6 autoscaling |

## 9. Deployment & rollout

- Stage with 2 test DIDs → assign a pool number to the demo tenant → pilot tenant on
  a real number.
- Runbook: Plivo outage behavior (calls fail at provider, nothing to fail over to in
  v1 — documented honestly), gateway restart behavior, pool exhaustion alert.
- Second trunk (Exotel, via a second `ProviderEvents` adapter) and Mode B are the
  resilience/scale follow-ups, triggered by volume or a rate ceiling, not built
  speculatively.
- Exit criteria: pilot tenant taking real customer calls on their assigned number for
  one week with < 1% failed-call rate.

---

## Status note (2026-07-04)

Shipped: the DID pool + endpoint layer, the outbound-call API, the Plivo messaging
providers, and — the load-bearing fix everything else depends on — **real per-call
routing**, replacing the hardcoded demo tenant/endpoint the agent had used since
Milestone A. The telephony gateway itself is built for real (not a stub) but,
consistent with every other infra-dependent feature this session, isn't
live-call-tested — there's no Plivo account or running LiveKit server in this
environment.

- **Real per-call routing (the actual core of this phase):** `agent.py` no longer
  hardcodes `TENANT_ID`/`ENDPOINT_ID` — `CallContext.from_room()` reads
  `entry_point`/`tenant_id`/`caller_id`/`callee_id`/`direction`/`call_id` off the
  LiveKit room's own metadata, falling back to the old demo constants only when a
  room has none (console mode, ad-hoc dispatch). `GET /runtime-config` now resolves
  by `entry_point` alone when `tenant_id` is omitted (PSTN genuinely doesn't know the
  tenant a priori — that's the whole point of the DID being the routing key), while
  keeping the tenant-match check as defense-in-depth when the caller already knows
  it. `/embed-tokens` now best-effort creates the LiveKit room with this same
  metadata shape before minting a join token — a real fix for the *existing* embed
  widget path too, not just new PSTN code, wrapped so it's a no-op today (no LiveKit
  server reachable) and correct the moment one exists.
- **`did_pool` table** (global inventory, no RLS — same shape as `plans`): assign
  (race-safe `SELECT ... FOR UPDATE`, 409 on conflict), release (30-day
  cooling-off, auto-reactivates on next read, no cron job), list available/mine.
  `telephony_endpoints` creation now rejects a `pstn_did` address that isn't
  actually assigned to the caller's tenant — closes the "type in any number" gap the
  pool exists to prevent.
- **`POST /outbound-calls` / `GET /outbound-calls/{id}`:** real Plivo Call API
  client, per-tenant concurrent-call cap, 501-gated on missing credentials exactly
  like every other optional-infra feature this session. The created `Call` row's id
  threads through `answer_url`'s query string → the gateway → room metadata, so the
  agent attaches to the *same* row instead of creating a duplicate — a real
  double-booking bug caught and fixed while wiring this up, not shipped and found
  later.
- **`AI/services/telephony-gateway`** (new self-hosted service, own `pyproject.toml`,
  24 passing tests): `POST /plivo/answer` (returns the Stream XML), `POST
  /plivo/status` (lifecycle logging), `WS /plivo/stream` (the actual bidirectional
  audio). A dependency-free μ-law codec + naive linear resampler
  (`audio_codec.py`) rather than stdlib `audioop`, which was removed in Python 3.13
  (PEP 594) — this repo spans Python >=3.10, so an audioop-based implementation
  would silently break on newer interpreters. `RoomBridge` uses the real
  `livekit.rtc` client (the same SDK `AI/agent` itself runs on) to publish/subscribe
  real audio tracks — structurally correct, not a mock, but unverified against a
  live call.
- **Connectors gain a `plivo` provider** (SMS + WhatsApp, mirroring the existing
  Twilio/Meta-Cloud adapters) so a tenant onboarded for voice gets messaging with
  zero extra vendor relationships. `WhatsAppAdapter` defaults to `meta_cloud` when
  `provider` is unset, so every connector created before this phase keeps working
  unchanged.
- **Portal:** Settings → Phone Numbers tab (claim/release, owner-only — verified
  live: claim removes the number from the pool and adds it to "your numbers" with a
  real toast, release starts cooling-off); Endpoints page's "Phone number" kind is
  no longer a disabled "Coming soon" button — it's real, sourced from the tenant's
  assigned pool numbers, and correctly rejects a duplicate address (caught during
  verification: tried to reuse the seeded demo endpoint's number, got a clean 409,
  confirmed the validation path works before moving to a fresh number).
- **Provider decision revised mid-build** (see §2's table): the original SIP-trunk
  design assumed Exotel; user pushback on cost led to researching Plivo, which
  turned out to have the more decisive advantage — a documented `bidirectional`
  WebSocket audio-streaming API purpose-built for bring-your-own-bot, meaning v1
  needs **no SIP infrastructure at all** (no `livekit-sip`, no static IPs, no NLB) —
  just the gateway service above. Exotel is kept as the named second-trunk
  candidate; the gateway's `ProviderEvents` design is already adapter-shaped for it.
- **One real environment bug found and fixed during verification, unrelated to the
  Phase 4 code itself:** the dev backend's `uvicorn --reload` was silently spawning
  its worker subprocess under the *system* Python (`C:\Python313\python.exe`)
  instead of the project's `.venv` interpreter — a multiprocessing/reloader
  interaction specific to this Windows environment, not a project bug. The new
  routes existed correctly in source (confirmed via direct introspection) but 404'd
  live because the actual serving process was running stale/wrong code. Fixed for
  this session by running uvicorn without `--reload`; worth a from-scratch
  investigation before relying on `--reload` again in this environment.

**Deviations / deferred** (added to `TODO.md`):
- No live Plivo account or running LiveKit server — the gateway, outbound calls, and
  Plivo messaging providers are real, tested code, not verified against an actual
  phone call. Exactly the same status `/test-agent` and the embed widget's voice
  connection have carried since Phase 3.
- DTMF events are received and logged by the gateway but not wired to
  flow-engine's `TransferNode` — live in-call transfer needs live flow-engine
  execution, an already-tracked gap from Phase 3.2.
- No Egress/native-recording pipeline — recordings would come from Plivo's own
  call-recording + API fetch, not built this phase.
- No second-trunk failover, no DLT registration (a real legal/business task, not
  engineering), no load/soak test.
- Audio resampling is a simple repeat/average implementation (documented in
  `audio_codec.py`), not a proper sinc-based resampler — adequate for narrowband
  telephony voice into an STT/TTS pipeline, a real quality tradeoff if ever
  revisited for music-on-hold or higher-fidelity use cases.

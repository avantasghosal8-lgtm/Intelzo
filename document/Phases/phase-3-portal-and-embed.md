# Phase 3 — Tenant Portal & Embeddable Voice Widget

**Owner:** Frontend engineer (+ backend engineer for token endpoints)
**Duration:** 3–4 weeks
**Depends on:** Phase 2 (CRUD + usage APIs live)
**Can run in parallel with:** Phase 4

---

## 1. Objective

Give tenants a self-service UI to manage flows, voice settings, and endpoints, and to
view call analytics — plus a **ready-made embeddable voice widget** tenants drop onto
their own websites to talk to their agent over LiveKit.

---

## 2. Base repos and adaptation strategy

### [`livekit-examples/agent-starter-react`](https://github.com/livekit-examples) → `portal/`

Next.js voice-AI frontend. We keep its LiveKit plumbing and build the portal around it.

| Keep | Replace / add |
|---|---|
| LiveKit room connection hooks, audio visualizer, live transcript components | LiveKit sandbox token endpoint → our `POST /embed-tokens` |
| Session UI (used as the portal's **"Test your agent"** page) | Add all portal pages below; our JWT auth against `/auth/login` |
| Component patterns (App Router, Tailwind) | Intelzo branding, shadcn/ui component set |

### [`livekit-examples/agent-starter-embed`](https://github.com/livekit-examples/agent-starter-embed) → `embed/`

Next.js embed voice-assistant button (popup voice UI + transcripts over LiveKit JS SDK).

| Keep | Replace / add |
|---|---|
| Embed loader script + floating button + popup voice session UI | Token fetch → our backend with a **tenant embed key** |
| Transcript rendering, mic handling | Per-tenant theming (colors/logo/greeting served from config) |
| Build setup for the distributable script | Domain allowlist check; usage attribution via `endpoint_id` |

Tenant installs:

```html
<script src="https://embed.intelzo.in/widget.js" data-intelzo-key="emb_a1b2c3"></script>
```

`emb_a1b2c3` is a `telephony_endpoints` row (`kind='web_embed'`, `address='emb_a1b2c3'`).
The widget calls `POST /v1/embed-tokens {embed_key}` → backend validates key + `Origin`
against the tenant's domain allowlist → returns a short-lived (5 min) LiveKit token for
a fresh room with metadata `{tenant_id, endpoint_id}` → agent dispatches, fetches
runtime-config for that endpoint, conversation starts. No tenant user auth involved —
the embed key is the credential; rate-limited per key.

---

## 3. Portal structure

```
portal/ (Next.js App Router, TS, Tailwind + shadcn/ui, TanStack Query, recharts)
  /login
  /dashboard          KPI tiles: calls today, minutes MTD, success rate, plan usage %
  /calls              filterable table → /calls/[id]: timeline, transcript, audio player
                      (recording streamed via presigned S3 URL), outcome JSON
  /flows              list → /flows/[id]: v1 form-based editor (system prompt, greeting,
                      tool webhooks, handoff number) + versioning + Publish button
  /voice-settings     voice_configs CRUD: language, STT/TTS/LLM provider dropdowns
                      (sarvam | whisper | indic_tts), voice picker with audio preview
  /endpoints          telephony_endpoints: embed keys (with copy-paste snippet),
                      phone numbers (read-only until Phase 4), config/flow assignment
  /test-agent         embedded live session against the tenant's own agent
                      (reuses agent-starter-react session components)
  /usage              charts: calls/day, minutes/day, STT seconds, TTS chars vs plan
  /settings           tenant profile, users & roles, API keys, embed domain allowlist
```

Roles: `owner` (all), `admin` (all but billing/users), `viewer` (dashboard, calls, usage).

## 4. Backend additions in this phase

```
POST /v1/embed-tokens        {embed_key} + Origin check → {livekit_url, token, room}
GET  /v1/voices?provider=    voice catalog for the picker (static JSON per provider)
GET  /v1/calls/{id}/recording-url    → presigned S3 URL (60 s expiry)
GET  /v1/usage/daily?from=&to=       → per-day series for charts
```

## 5. Technical tasks

1. Fork both repos into `portal/` and `embed/`; strip LiveKit-sandbox auth.
2. Portal auth: login page, JWT storage (httpOnly cookie via Next.js route handlers),
   tenant context provider, role-based nav.
3. Build pages in the order: dashboard → calls (+detail) → voice-settings → flows →
   endpoints → test-agent → usage → settings.
4. Embed: token flow, theming from endpoint config, domain allowlist enforcement,
   widget bundle published to S3 + CloudFront (`embed.intelzo.in`).
5. Charts on `/usage` and `/dashboard` fed by `GET /usage/daily`.
6. E2E happy path (Playwright): login → edit flow → publish → test-agent call →
   transcript appears in /calls.

## 6. Testing & validation

| Test | Pass criteria |
|---|---|
| Tenant A user cannot see tenant B data via any portal route or direct API call | enforced by JWT tenant + RLS (Phase 2 suite re-run against portal endpoints) |
| Embed widget on an allowlisted domain | call connects, correct tenant config, transcript in portal within seconds of call end |
| Embed key on a non-allowlisted origin | token refused (403) |
| Publish flow → next call | new flow live without agent restart (runtime-config cache invalidated) |
| Voice preview | plays sample audio for each provider/voice |
| Lighthouse on portal | ≥ 90 accessibility, sane bundle size for widget (< 150 kB gz loader) |

## 7. Deployment & rollout

- Portal: containerized Next.js on EKS behind ALB (`app.intelzo.in`).
- Embed widget: static bundle → S3 + CloudFront; versioned (`widget.js` → latest,
  `widget-v1.js` pinned) so tenant sites never break on deploy.
- Rollout: internal tenant first, then the two pilot tenants.
- Exit criteria: pilot tenant self-serves a flow edit and embeds the widget on a real
  site without engineering help.

> **Status — 2026-07-03.** Full page skeleton built and verified live against the
> real Phase 2 backend + seeded demo tenant (Playwright-driven browser session, real
> Postgres/Redis, zero console errors, screenshots confirmed real data end-to-end).
> All 8 portal pages (`UI/portal`, Next.js 16 App Router + Tailwind + shadcn/ui +
> TanStack Query + recharts), the embed widget shell (`UI/embed`: vanilla
> `widget.js` loader + `/session` iframe page), and the backend additions this phase
> needed (7 new routers — `calls`, `voices`, `usage`, `tenant`, `users`, `api_keys`,
> `embed_tokens` — plus `PATCH /telephony-endpoints/{id}`, `POST
> /call-flows/{id}/new-draft`, and fixing the pre-existing
> `invalidate_runtime_config_cache` dead-code bug from Phase 2) are done, with 55 new
> backend tests (100 total, all green).
>
> **Deviations from this doc, flagged rather than silent:**
> - Built a **fresh Next.js app**, not a fork of `livekit-examples/agent-starter-react`
>   / `agent-starter-embed` — no verified git-clone access this session, and both
>   repos needed heavy rework anyway. Own LiveKit integration via `livekit-client` +
>   `@livekit/components-react` instead.
> - **Self-hosted only, no AWS-specific code** — `Backend/api/app/settings.py`'s new
>   `object_storage_*`/`livekit_*` settings are S3-compatible/generic, not
>   AWS-SDK-flavored, per explicit user decision. Neither is configured yet (blank
>   defaults), so `GET /calls/{id}/recording-url` returns `501` and `/test-agent` +
>   the embed widget's `room.connect()` are structurally complete but not
>   live-connectable until the user stands up self-hosted LiveKit + object storage.
> - Dropped the doc's `/v1/` prefix on new routes to match Phase 2's already-shipped
>   bare paths (`/auth/login`, `/voice-configs`, etc.).
> - `POST /call-flows/{id}/publish` still archives **every** other published flow
>   tenant-wide (Phase 2's original design) — Phase 3 didn't redesign this even
>   though `/flows` (list) + `/endpoints` (per-endpoint flow assignment) structurally
>   imply multiple concurrently-published flows might eventually be wanted. Flagged
>   as an open product question, not resolved.
> - Flow editor's tool-webhook/handoff-number fields save into `flow_json` (no
>   `intelzo_schemas.FlowConfig` change) but are visibly labeled "not yet consumed by
>   the agent" in the UI — same underlying gap Phase 2's status note already flagged.
> - Voice preview button is permanently disabled (tooltip: no sample audio exists) —
>   `preview_url` is `null` for every catalog entry.
> - One real bug found and fixed **during** this session's own browser verification
>   (not by a user report): `/usage`'s date-range `from` value was recomputed inline
>   on every render instead of memoized, which changed TanStack Query's cache key
>   every render and kept the daily-usage query perpetually re-fetching instead of
>   ever reaching `success` — charts stayed stuck on their loading skeleton
>   indefinitely. Fixed with `useMemo` keyed on `days`. Also fixed a Base UI
>   controlled/uncontrolled `Select` console warning on `/test-agent` (state
>   initialized to `undefined` instead of `""`).
> - Learned mid-session: this repo's `tests/conftest.py` `TRUNCATE`s the same local
>   Postgres the dev server uses (no separate test DB) — running `pytest` wipes any
>   manually seeded demo data as a side effect. Re-run `scripts/seed.py` after tests,
>   not just once at the start of a session, if you need the demo tenant present for
>   manual/browser verification.

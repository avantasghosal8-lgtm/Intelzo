# Phase 2 — Multi-Tenant Backend & Config Service

**Owner:** Backend engineer (+ voice-agent engineer for agent-side wiring)
**Duration:** 3–4 weeks
**Depends on:** Phase 1 (agent already calls the stubbed `/runtime-config`)

---

## 1. Objective

Introduce **tenants with strong logical isolation** and per-tenant voice/workflow
configuration while keeping infra shared. Replace the Phase 1 runtime-config stub with
a real control-plane API, and start recording usage on every provider call.

Reference patterns (from Req.txt): the WorkOS multi-tenant SaaS guide (tenant context,
isolation, scaling) and the AWS SaaS Architecture Fundamentals whitepaper (tenant
isolation, RLS). We copy patterns, not code.

---

## 2. Scope

In scope:
- FastAPI control-plane service (`backend/`), Postgres 15 on RDS, Alembic migrations.
- Domain model + Row-Level Security.
- Tenant-aware auth (JWT) for portal users; service tokens for the agent.
- `GET /runtime-config` (real), CRUD APIs for configs/flows, call + transcript ingestion.
- Usage-event ingestion (`usage_events` → `usage_metrics_monthly` rollup).

Out of scope: portal UI (Phase 3), SIP endpoints in use (Phase 4), plan enforcement/
billing math (Phase 5 — but the tables are created now).

---

## 3. Domain model

Single shared Postgres database, **pool isolation model**: every tenant-owned table has
`tenant_id UUID NOT NULL REFERENCES tenants(id)`, composite indexes lead with
`tenant_id`, and RLS enforces isolation at the DB layer.

```sql
tenants               (id, name, slug, status, plan_id, created_at)
users                 (id, tenant_id, email, password_hash, role,            -- role: owner|admin|viewer
                       last_login_at, created_at)                            -- UNIQUE(tenant_id, email)
voice_configs         (id, tenant_id, name, language,                       -- e.g. 'hi-IN'
                       stt_provider, stt_params jsonb,                       -- 'sarvam' | 'whisper'
                       tts_provider, tts_params jsonb,                       -- 'sarvam' | 'indic_tts'
                       llm_provider, llm_params jsonb,
                       is_default boolean, created_at, updated_at)
call_flows            (id, tenant_id, name, version, status,                 -- draft|published|archived
                       flow_json jsonb,                                      -- state machine / prompt spec
                       created_at, updated_at)
telephony_endpoints   (id, tenant_id, kind,                                  -- 'pstn_did' | 'web_embed' | 'sip_uri'
                       address,                                              -- E.164 number or embed key
                       voice_config_id, call_flow_id,
                       direction,                                            -- inbound|outbound|both
                       status, created_at)                                   -- UNIQUE(address) globally
calls                 (id, tenant_id, endpoint_id, direction,
                       livekit_room, caller_id, callee_id,
                       started_at, answered_at, ended_at, duration_seconds,
                       status,                                               -- ringing|active|completed|failed
                       outcome jsonb,                                        -- flow result (booking made, etc.)
                       recording_s3_key)
transcripts           (id, tenant_id, call_id, seq, speaker,                 -- 'user'|'agent'
                       text, language, started_ms, ended_ms, created_at)
usage_events          (id, tenant_id, call_id, provider,                     -- 'sarvam_stt'|'whisper'|'sarvam_tts'|'indic_tts'|'sarvam_llm'
                       metric,                                               -- 'stt_seconds'|'tts_characters'|'llm_tokens'|'call_minutes'
                       quantity numeric, occurred_at)
usage_metrics_monthly (tenant_id, month,                                     -- PK(tenant_id, month)
                       calls_count, call_minutes, stt_seconds,
                       tts_characters, llm_tokens, computed_at)
plans                 (id, name, price_inr_month,                            -- Phase 5 fills logic
                       included_call_minutes, included_tts_chars,
                       included_stt_seconds, overage_policy jsonb)
api_keys              (id, tenant_id, name, key_hash, scopes, created_at, revoked_at)
```

`flow_json` v1 is deliberately simple — a prompt-based spec the agent can execute
without a flow engine:

```json
{
  "type": "prompt",
  "system_prompt": "You are the receptionist for {{tenant.name}} ...",
  "greeting": "Namaste! ...",
  "tools": [ { "name": "book_appointment", "webhook": "https://tenant.example/hook", "schema": {...} } ],
  "handoff": { "on": ["human_requested"], "transfer_to": "+91..." }
}
```

A graph/state-machine `type: "flow"` variant can be added later without schema changes.

### Row-Level Security

```sql
ALTER TABLE calls ENABLE ROW LEVEL SECURITY;         -- (and FORCE, on all tenant tables)
CREATE POLICY tenant_isolation ON calls
  USING (tenant_id = current_setting('app.tenant_id')::uuid);
```

- App connects as `app_user` (not table owner, so RLS applies; `FORCE ROW LEVEL SECURITY` as backstop).
- Request middleware resolves tenant from the JWT and runs
  `SET LOCAL app.tenant_id = '<uuid>'` inside the request transaction
  (SQLAlchemy event on transaction begin).
- Internal/agent service role may set any tenant_id but **must** set exactly one —
  a separate `service_user` role has the same policies; there is no "bypass RLS" path
  in application code. Migrations run as the owner role.
- Defense in depth: repositories still filter by `tenant_id` explicitly; RLS is the
  backstop that turns a missed filter into zero rows instead of a data leak.

---

## 4. API design

Base: `https://api.intelzo.in/v1`. Auth: `Authorization: Bearer <JWT>` (portal users,
tenant-scoped) or `X-Service-Token` (agent/internal, per-call tenant passed explicitly).

### Runtime config (called by the agent at call start — the hot path)

```
GET /runtime-config?tenant_id=<uuid>&entry_point=<address>
  entry_point: called DID ("+911141xxxxxx"), embed key ("emb_a1b2"), or campaign id
  → 200
  {
    "tenant_id": "...", "endpoint_id": "...",
    "language": "hi-IN",
    "stt": {"provider":"sarvam","params":{...}},
    "llm": {"provider":"sarvam","params":{...}},
    "tts": {"provider":"sarvam","params":{...}},
    "flow": { ...call_flows.flow_json (published version)... },
    "limits": {"max_call_minutes": 15, "monthly_minutes_remaining": 2140}
  }
  → 404 unknown entry_point   → 402 tenant over hard limit (agent plays polite message)
```

Resolution: `telephony_endpoints.address = entry_point` → joins `voice_configs` +
published `call_flows`. Cached in Redis 60 s (key `rc:{address}`), invalidated on any
config write. Budget: p95 < 50 ms (it delays call pickup).

### Tenant-facing CRUD (consumed by the portal in Phase 3)

```
POST   /auth/login                          → JWT {sub, tenant_id, role}
GET    /me
GET|PATCH /tenant                            (name, branding)
GET|POST|PATCH|DELETE /voice-configs[/{id}]
GET|POST|PATCH        /call-flows[/{id}]     POST /call-flows/{id}/publish
GET|POST|DELETE       /telephony-endpoints[/{id}]
GET    /calls?from=&to=&status=&page=        GET /calls/{id}   GET /calls/{id}/transcript
GET    /usage?month=2026-07                  → usage_metrics_monthly + daily series
POST   /embed-tokens                         → short-lived LiveKit token for the widget (Phase 3)
```

### Internal (agent → backend)

```
POST /internal/calls               (call started: room, endpoint_id, caller)
PATCH /internal/calls/{id}         (answered_at / ended_at / status / outcome / recording key)
POST /internal/calls/{id}/transcript-batch    [{seq, speaker, text, started_ms, ended_ms}]
POST /internal/usage-events        [{call_id, provider, metric, quantity, occurred_at}]
```

`usage-events` is fire-and-forget from the agent's `UsageRecorder` (batched every 5 s
and on call end; buffered to Redis if the backend is briefly unavailable).

---

## 5. Agent-side wiring (replaces Phase 1 stubs)

1. `UsageRecorder` in `libs/intelzo-providers` now posts to `/internal/usage-events`:
   - `SarvamSTT`/`WhisperSTT` report `stt_seconds` per final transcript.
   - `SarvamTTS`/`IndicTTS` report `tts_characters` per synthesize call.
   - `SarvamLLM` reports `llm_tokens` (prompt + completion).
2. Call lifecycle hooks post to `/internal/calls` and stream transcript batches.
3. Runtime-config fetch honors `402` (over limit) → plays configured message, hangs up.

---

## 6. Technical tasks

1. Scaffold `backend/` (FastAPI, SQLAlchemy 2.0 async, Alembic, pytest, ruff/mypy).
2. Migration 001: all tables above + RLS policies + roles (`app_user`, `service_user`).
3. Auth: bcrypt/argon2 password hashing, JWT issue/verify, role guard dependency,
   tenant-context middleware (`SET LOCAL app.tenant_id`).
4. Implement runtime-config resolver + Redis cache + invalidation.
5. CRUD endpoints with tenant-scoped repositories; OpenAPI docs.
6. Internal endpoints + service-token auth; usage-event batch insert
   (`COPY`/`executemany`, idempotency on `(call_id, provider, metric, occurred_at)`).
7. Nightly + on-demand rollup job: `usage_events` → `usage_metrics_monthly`
   (APScheduler in-process now; K8s CronJob in Phase 6).
8. Seed script: demo tenant, config, flow, `web_default` endpoint — Phase 1 agent must
   work unchanged against the real endpoint.
9. Wire agent `UsageRecorder` + call lifecycle (joint task with voice-agent engineer).

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| RLS suite: connect as `app_user` with tenant A context, query tenant B rows | 0 rows, on every tenant table (parameterized test) |
| Missing tenant context | queries fail / return nothing, request 500s loudly (never silently unscoped) |
| Runtime-config latency (cached / uncached) | p95 < 50 ms / < 150 ms |
| End-to-end: web call → calls row, transcript rows, usage_events for STT/TTS/LLM | quantities within 5% of provider-reported billing |
| Two tenants, different providers (A=sarvam, B=whisper+indic_tts) | each call builds the right pipeline |
| Load: 50 concurrent runtime-config + usage ingestion for 20 parallel calls | no errors, p95 within budget |

## 8. Deployment & rollout

- `backend` Helm chart on EKS (dev namespace), RDS Postgres (Multi-AZ off in dev),
  ElastiCache Redis, secrets in AWS Secrets Manager.
- CI: migrations run in a job before deploy; `alembic upgrade head` gated on backup.
- Exit criteria: Phase 1 demo re-run entirely through real backend with two seeded
  tenants, RLS test suite green, usage rows visible for every call.

> **Status — 2026-07-03.** Implemented and verified live against a real Postgres +
> Redis (local Docker, `Backend/api/docker-compose.yml` — AWS deployment deferred,
> see `TODO.md`): full schema + RLS (migration `b95a305d3ca1`), JWT auth +
> service-token auth, real `GET /runtime-config` with Redis caching, CRUD for
> voice-configs/call-flows/telephony-endpoints, internal call-lifecycle + usage-event
> + transcript-batch endpoints, the usage rollup job (APScheduler nightly + on-demand
> `POST /internal/rollup`), and `AI/agent` fully wired to it (config fetch, usage
> metering via `AgentSession`'s own `metrics_collected` events rather than hand-wrapped
> providers, call lifecycle, end-of-call transcript batch). 45 Backend/api tests green,
> including the full RLS isolation suite; verified end-to-end via `BackendClient`
> against the live server with rows confirmed directly in Postgres.
>
> **Deviations from this doc, flagged rather than silent:**
> - Only **one** demo tenant seeded (`scripts/seed.py`), not two — the "two tenants,
>   different providers" test in §7 isn't covered yet. `AI/services/whisper` and
>   `AI/services/indic-tts` (Phase 1) both work standalone but aren't wired into a
>   second seeded tenant's `voice_configs` row yet.
> - Usage events are sent **individually**, not batched every 5s as §4 describes —
>   simplification given low per-call event volume; revisit if this becomes a real
>   load concern (§7's 50-concurrent-call load test also hasn't been run yet).
> - Transcripts are sent as **one batch at call end** (from `session.history`), not
>   streamed incrementally during the call — simpler, but means a crashed agent
>   process loses that call's transcript entirely. Real-time streaming is the more
>   robust design; not done here.
> - Runtime-config latency **not formally measured** against the p95 < 50ms/150ms
>   budget (§7) — the Redis caching path exists and was exercised by tests, but no
>   dedicated latency benchmark was run.
> - `flow_json`'s `tools`/`handoff` fields (§3) aren't modeled in
>   `intelzo_schemas.FlowConfig` yet — the runtime-config resolver silently drops them
>   (see `runtime_config.py`'s `_flow_config_fields`). Fine while nothing produces them;
>   revisit before building flows that need tool-calling or human handoff.

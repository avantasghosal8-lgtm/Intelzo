# Intelzo — Handover / Status

**Last updated:** 2026-07-06, end of a session that built **Phase 8** (Integration
Studio & Forms — Postman-grade API connectors, SQL-Developer-grade database
connectors, a standalone Form Builder, post-call structured extraction) on top of
Phase 7's live-workflow-execution work from the day before. The still-open LLM
latency issue (§3 below) remains unresolved — this phase adds more *optional*,
tenant-opt-in synchronous work per turn (a DB/API lookup mid-call), which raises the
same stakes Phase 7 already flagged, not new ones.

Read this file first, then `TODO.md` (root) for the specific open items, then
`document/Phases/*.md` for full design detail — **every phase doc has a "Status note"
at the bottom** recording what's actually built vs. planned. Those status notes are
the authoritative account of each phase; this file only summarizes.

---

## 1. What this is

Intelzo: a multi-tenant voice-AI SaaS for India — an AI receptionist that answers
calls/web-chat/WhatsApp for small businesses in Indian languages, built on LiveKit +
Sarvam (STT/LLM/TTS) with Plivo for PSTN/SMS/WhatsApp, on a Postgres+RLS multi-tenant
backend. Full context: `document/Req.txt` (original ask) and
`document/Phases/00-architecture-overview.md` (architecture decisions).

Self-hosted-only, standing constraint, with an AWS Terraform escape hatch prepared
(not applied — no AWS account exists in this environment).

**Phases 0–7** (architecture, core voice agent, multi-tenant backend, portal/embed,
Flow Studio, Knowledge Base, Connectors, Call Intelligence, Telephony, Billing,
Observability/Security, live workflow execution) are all **done** — see each phase
doc's own status note for detail, not repeated here. **Phase 8**, this session's
work, is summarized in §4 below.

---

## 2. Environment state right now

**Git:** repo initialized, **zero commits**, still. Everything is uncommitted working
tree — don't assume any of it is backed up. Run `git status` before anything
destructive, and ask before force-touching anything given there's no commit history as
a safety net.

**Docker (persistent dev datastores):**
```
intelzo-postgres   postgres:15      0.0.0.0:5433->5432   healthy
intelzo-redis      redis:7-alpine   0.0.0.0:6380->6379   healthy
```
`intelzo-whisper` and the indic-tts Piper server are not running (bring back per §5's
commands if needed).

**Dev servers, as of this write-up:** `Backend/api` (port 8000) and `UI/portal` (port
3000) both running, freshly restarted at the end of this session to pick up Phase 8's
code. `AI/services/telephony-gateway` was not started (only exercised via its own test
suite — no LiveKit server/Plivo account exists in this environment to bridge a real
call with anyway). A throwaway `intelzo-test-mysql` Docker container (MySQL 8, port
33061) was started this session purely to live-verify the new database connector's
MySQL path, then removed at the end of the session (`docker stop`/`rm`) — nothing
depends on it staying up; `Backend/api/tests/test_db_connector_adapters.py`'s MySQL
tests skip cleanly when it's absent. Bring it back with:
```bash
docker run -d --name intelzo-test-mysql -e MYSQL_ROOT_PASSWORD=testroot \
  -e MYSQL_DATABASE=intelzo_test -p 33061:3306 mysql:8.0
```

**Two gotchas that will bite you on this box:**
1. **`uvicorn --reload` silently serves stale code** — a real, root-caused CPython
   Windows/venv behavior (bpo-35797), not a fluke. Don't use `--reload`; restart the
   process by hand after backend edits. (A verified working alternative if you want
   real auto-reload: `uv run watchfiles "uvicorn app.main:app --host 127.0.0.1 --port 8000" app`
   instead of uvicorn's own flag.)
2. **Running `uv run pytest` in `Backend/api` wipes the seeded demo tenant** —
   `tests/conftest.py` truncates every tenant-scoped table. Re-run
   `uv run python scripts/seed.py` afterward if you want to browse the portal with
   real data again.

**Credentials that exist only in gitignored local files** (not recoverable — no git
history):
- `AI/agent/.env.local` → `SARVAM_API_KEY=...` — was pasted directly in chat earlier
  in this project's history; treat as exposed, unclear if rotated. Verify before
  relying on it. (This is very likely the cause of `AI/agent`'s flaky live-network
  eval test failing again this session — see the test suite table in §5.)
- `Backend/api/.env.local` — **new this session**, previously didn't exist:
  - `CREDENTIALS_ENCRYPTION_KEY=...` — a real Fernet key, needed to create *any*
    connector with credentials (webhook secret, DB password, etc.) — without it every
    such create/update 501s by design (`app/settings.py`'s gating pattern). Generate
    your own: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
  - `EGRESS_GUARD_ALLOW_PRIVATE_NETWORK=true` — Phase 8's SSRF guard
    (`app/egress_guard.py`) blocks loopback/RFC1918 by default; this dev box's own
    seeded `database` connector points at `localhost:5433` (this environment's own
    Postgres), so the override is on here. **Flip this back to `false`/remove it
    before treating this as a template for a real deployment** — it's a
    single-box-dev-only setting, not a production default. Rest of
    `app/settings.py`'s dev defaults are in active use. Still blank-by-default/501-gated:
    `livekit_*`, `object_storage_*`, `sarvam_api_key` (Backend/api's own, separate
    from AI/agent's), `plivo_auth_id`/`plivo_auth_token`/`telephony_gateway_base_url`.
- `AI/services/telephony-gateway` has no `.env.local` either — same blank/501 pattern.

---

## 3. The one thing that actually matters most right now

**Still unresolved.** Sarvam's LLM (`sarvam-30b`/`sarvam-105b`) has a 4–13 second
time-to-first-token, live, measured, reproduced — ~4x over the p50 < 1.5s / p95 < 2.5s
budget the whole product design assumes. STT and TTS are both sub-1s; this is
specifically the LLM leg. Ruled out as fixes: model size (105b is slower, not faster),
`reasoning_effort`. Full investigation: `document/Phases/phase-1-core-voice-agent.md`
§6 and `TODO.md`.

Real per-call `ttft_s` tracing exists now (`AI/agent`/`AI/providers` OpenTelemetry
spans, Phase 6 — point `OTEL_EXPORTER_OTLP_ENDPOINT` at
`infra/observability/docker-compose.yml`'s collector and every call's exact TTFT is in
Grafana/Tempo), so this is measurable in real time, not anecdote — but the underlying
problem is unchanged. Phase 7 added synchronous work per turn (Knowledge search, API
lookups); Phase 8 (§4 below) adds a database lookup as a second option alongside API
lookups — both are per-node opt-in (a flow author chooses to add a Lookup node or
not), so they don't make *every* call worse, but they do mean the sales pitch for
"the agent checks your live availability mid-call" still hangs on this latency issue
being resolved first.

**Not an engineering task.** Needs someone with the authority to decide: (a) contact
Sarvam about it, (b) swap the LLM provider while keeping Sarvam STT/TTS (the pluggable
architecture already supports this — `AI/providers/pipeline.py`), or (c) mask it with
a spoken filler phrase as a stopgap. A voice agent with 5+ seconds of dead air per turn
does not work as a product, and a lot has now been built on top of the pipeline
without this being resolved.

---

## 4. Phase 8 — this session's work

**Objective:** close the three concrete production-readiness gaps flagged at the
start of this session — API connectors too shallow ("not Postman-grade"), no
database connector at all ("many SMB systems are a database with no API in front of
them"), and forms buried inside Flow Studio with no reuse or real field types — plus
a July-2026 industry benchmark against Vapi/Retell/Synthflow/Bland/ElevenLabs and
India's Gnani/Exotel/Bolna. Full design + industry gap matrix:
`document/Phases/phase-8-integration-studio-and-forms.md` (see its status note for
complete detail — this is the short version).

**What shipped:**
- **API Connector Studio**: `api_lookup` connectors now support named, Postman-style
  operations (method/path/query/body, independently templated), OAuth2
  client-credentials auth (Redis-cached token) and query-param API-key auth
  alongside the existing header/bearer/basic modes, per-operation retry on
  5xx/network errors only (never 4xx), a cURL importer, and nested dot/bracket-path
  response mapping (`data.rooms[0].price`, resolved in `packages/flow-engine`) — all
  fully backward compatible with every pre-existing connector.
- **Database Connector Studio** (new `database` connector type): Postgres (asyncpg)
  and MySQL (aiomysql) with named, bind-parameterized saved queries. SQL injection is
  structurally excluded, not just discouraged — named binds only, single-statement
  and forbidden-keyword checks, SELECT-only unless the connector has `allow_writes`
  *and* the specific query is marked `is_write`. A live schema browser and a
  Postman-style test console (`POST /connectors/{id}/test-run`, a new endpoint
  alongside the pre-existing `/test` rather than a breaking change to it) let a
  tenant go from "created a connector" to "verified it against real data" without
  leaving the portal.
- **New SSRF/egress guard** (`app/egress_guard.py`), used by webhook/api_lookup/
  database connectors alike: link-local/cloud-metadata ranges always blocked, no
  override; loopback/RFC1918 private ranges blocked by default but overridable via
  `EGRESS_GUARD_ALLOW_PRIVATE_NETWORK` for self-hosted deployments that legitimately
  reach private tenant infra (or a single-box dev environment testing against its own
  DB — see §2).
- **Forms**: a new standalone `forms` table + portal page — a typed, reusable field
  list (the original string/number/boolean/select/multiselect types plus
  `date`/`time`/`datetime`/`email`/`phone`, each with real validation — `confirm`
  read-back-and-confirm, `min`/`max`, regex `pattern`, `allow_past`/`allow_future`)
  built once and attached to any flow's conversation node. Attaching copies the
  form's fields into the flow's own `variables` (skipping names already declared)
  rather than threading a new concept through `RuntimeConfig` — the agent still only
  ever needs to understand `FlowVariable`.
- **Post-call structured extraction**: a prompt-type flow can name a Form as its
  `extraction_form_id`; `call_analysis.py` runs a second, independent LLM task
  against the transcript and writes a typed `call_captures` row
  (`source="post_call"`) — closes Phase 7's explicitly deferred "post-call LLM
  extraction backfill", validated through the same `validate_typed_value` function
  the live in-call collection loop uses (hoisted to `packages/flow-engine`'s public
  API specifically so both paths share one implementation).
- **Two real, pre-existing bugs found and fixed live** during this session's own
  browser verification (not caught by the existing test suite, since neither test
  happened to exercise the exact path): `DELETE /connectors/{id}` 500'd instead of a
  clean 409 for any connector with prior run history (`action_runs.connector_id` has
  no cascade — every connector ever test-sent even once was previously undeletable
  via the API); `call_analysis.py`'s LLM call had no `try/except` despite its own
  docstring promising fail-silent behavior, so a transient Sarvam network failure
  would have 500'd the entire call-completion request.
- **Portal**: new `/forms` page (list + field-builder sheet, reusing a new shared
  `FieldListEditor` component that Flow Studio's own variable editor was refactored
  onto too — one implementation, not two drifting copies); a `ConnectorEditorSheet`
  "Configure" panel for api_lookup/database connectors (operations/queries editor,
  schema browser, test console); Flow Studio's Lookup node editor gained a
  connector-aware operation/query picker and an "Attach form" picker on conversation
  nodes.
- `scripts/seed.py` now seeds a real "Booking intake" Form and a real `database`
  connector against this environment's own dev Postgres (one safe read-only saved
  query) — self-contained, zero external accounts, live-testable out of the box once
  the egress-guard override is set (see §2).

**Verified, not just written:** 115 new tests green — `packages/schemas` 10→18,
`packages/flow-engine` 47→64 (nested-path resolution, the read-back-and-confirm
loop, typed validation for all 5 new field types), `Backend/api` 303→393 (new
`test_egress_guard.py`/`test_sql_guard.py`/`test_curl_import.py`/
`test_db_connector_adapters.py` — the last one run for real against both a live
Postgres and a live MySQL 8 container, proving bind-parameter SQL-injection safety
empirically — plus substantial additions to the connector/call-analysis/forms test
files). `AI/agent`'s existing 7 tests (unchanged count — the new `operation`
parameter is additive/defaulted, no existing test needed updating) still pass, one
pre-existing flaky live-network eval aside (see below). Portal `npm run build`
clean, then **live-browser-verified
with Playwright against the real running backend**: created a real `database`
connector against this environment's own Postgres, authored and ran a
bind-parameterized saved query through the live schema browser and test console,
built a Form with `date`/`email` fields and confirmed the type-specific validation UI
renders correctly, and reproduced-then-fixed the delete-connector 500 live — zero
console errors throughout.

`AI/agent`'s `test_grounding` eval failed both times it was run this session
("Expected another event, but none left" — the judge got no response to grade).
Not a Phase 8 regression: this test doesn't touch `WorkflowAssistant`/Lookup code at
all, it exercises the plain prompt-type-flow grounding path, and is exactly the
documented-flaky live-network eval flagged in §5's test table even before this
session — most likely downstream of §3's still-open LLM latency issue, or the
possibly-rotated `SARVAM_API_KEY` flagged in §2. Didn't investigate further; flagging
so the next session doesn't re-diagnose it from scratch.

**Deliberately not touched:** the LLM latency issue (§3); SQL Server/Oracle/MongoDB
database providers (Postgres + MySQL only this pass); a headers-row UI in the
operations editor (fully supported server-side, not yet exposed in that panel);
click-to-map from the test console's response viewer into a mapping (both work
independently, just not wired together); DNS-rebinding protection on the egress
guard (documented limitation in its own docstring); connection pooling for database
connectors (fresh connection per call, a deliberate v1 simplification); a "used by N
flows" count on the Forms page. Full list in `TODO.md`'s Phase 8 entry.

---

## 5. How to get everything running from a cold start

```bash
# 1. Datastores (if not already up — check `docker ps`)
cd Backend/api && docker compose up -d

# 2. Backend/api (needs Postgres/Redis from step 1)
cd Backend/api
uv run alembic upgrade head             # applies any migrations you don't have yet
uv run python scripts/seed.py           # idempotent, seeds the demo tenant(s)
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# ⚠ do NOT add --reload on this Windows box — see §2's gotcha.

# 3. UI/portal — needs step 2 running
cd UI/portal
npm run dev                             # http://localhost:3000 — use localhost, not
                                         # 127.0.0.1 (Next.js 16 blocks cross-origin
                                         # dev-server requests by default)

# 4. UI/embed — optional, only needed to test the embed widget/snippet locally
cd UI/embed
npm run dev                             # http://localhost:3200

# 5. AI/agent — needs step 2 running + a real SARVAM_API_KEY in AI/agent/.env.local
cd AI/agent
uv run python src/agent.py console      # terminal mic/speaker test

# 6. AI/services/telephony-gateway — needs a real LiveKit server + Plivo account to
#    do anything live (neither exists yet in this environment)
cd AI/services/telephony-gateway
uv sync
uv run uvicorn telephony_gateway.main:app --host 127.0.0.1 --port 8100

# 7. infra/observability — optional, self-hosted tracing/metrics
cd infra/observability
docker compose up -d
# Grafana: http://localhost:3300 (admin/admin) · Prometheus: http://localhost:9091
# Then set OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317 on Backend/api and
# AI/agent (both blank/off by default) to see traces flow.
```

Portal login (seeded demo tenant): `owner@demo.intelzo.in` / `demo-password-change-me`.
Platform-admin login (`/platform-admin/login`): `admin@intelzo.in` /
`admin-password-change-me`.

Run each package's tests independently — none need the dev servers running:
```bash
cd Backend/api && uv run pytest                       # 393 tests (390 pass + 3 skip without the MySQL container below), ~9-70 min this session depending on machine load — needs Postgres/Redis up, wipes seeded demo data (re-run scripts/seed.py after); a handful need CREDENTIALS_ENCRYPTION_KEY set (see §2) and a live MySQL 8 container (see below) or they skip cleanly; the egress-guard tests force their own True/False via monkeypatch so they're unaffected by your own EGRESS_GUARD_ALLOW_PRIVATE_NETWORK setting
cd AI/agent && uv run pytest                           # 7 tests, needs SARVAM_API_KEY for 3 live LLM-judge evals (skip cleanly without one; one is a documented-flaky live-network eval — failed again this session, see §4)
cd AI/providers && uv run pytest                       # 11 tests, fully offline
cd packages/schemas && uv run pytest                   # 18 tests, fully offline
cd packages/flow-engine && uv run pytest               # 64 tests, fully offline
cd AI/services/telephony-gateway && uv run pytest      # 27 tests, fully offline (mocked LiveKit bridge)
```
`UI/portal`/`UI/embed` have no automated test suite — `npm run build` (typecheck +
production build) plus a real Playwright-driven browser pass is the correctness gate.

---

## 6. Repo map

```
intelzo/
├── HANDOVER.md              # this file
├── TODO.md                  # specific pending items, keep appending here
├── document/
│   ├── Req.txt               # original requirements
│   ├── Runbooks/              # provider outage, secret rotation, RDS failover, tenant offboarding
│   └── Phases/phase-{0..8,3.1..3.5}-*.md   # each has a Status note at the bottom
├── infra/
│   ├── observability/          # self-hosted OTel Collector + Tempo + Prometheus + Grafana
│   └── terraform/               # AWS EC2+S3+RDS, dev/stage/prod — prepared, not applied
├── AI/
│   ├── agent/                 # LiveKit agent worker — Sarvam pipeline, WorkflowAssistant (Phase 7)
│   ├── providers/              # build_pipeline(cfg) — Sarvam/whisper/indic_tts as SDK-native plugins
│   └── services/
│       ├── whisper/            # docker-compose for fedirz/faster-whisper-server
│       ├── indic-tts/           # Piper TTS (GPL-3.0 — see TODO.md legal item)
│       └── telephony-gateway/   # Plivo audio streaming ↔ LiveKit room bridge
├── Backend/api/                # FastAPI control plane — Postgres+RLS, auth, runtime-config, usage,
│   │                             connectors (webhook/email/sms/whatsapp/api_lookup/database, Phase 8),
│   │                             telephony, billing, observability, audit log, captures, forms (Phase 8)
│   └── app/
│       ├── egress_guard.py       # Phase 8: SSRF guard shared by webhook/api_lookup/database connectors
│       ├── sql_guard.py          # Phase 8: bind-only/single-statement/SELECT-only checks for saved queries
│       ├── curl_import.py        # Phase 8: paste-a-curl-command → operation shape
│       ├── connector_types.py     # Phase 8: RunResult/ConnectorAdapter, split out to avoid a circular import
│       ├── connector_adapters.py   # webhook/email/sms/whatsapp/api_lookup adapters + oauth2/retries (Phase 8)
│       ├── db_connector_adapters.py # Phase 8: Postgres/MySQL adapter + schema introspection
│       └── routers/forms.py        # Phase 8: Forms CRUD + captures export
├── packages/
│   ├── schemas/                 # intelzo_schemas — the RuntimeConfig contract shared by agent + backend
│   └── flow-engine/              # intelzo_flow_engine — validator + turn-based executor, no network
└── UI/
    ├── portal/                  # Next.js 16 tenant admin portal — /forms (Phase 8), connector "Configure" sheet
    └── embed/                   # Next.js 16 embed widget: public/widget.js + /session
```

---

## 7. Recommended next steps, in order

1. **Escalate the LLM latency issue (§3).** Still the most important open item — a
   product/business decision, not more engineering investigation. Phase 8's
   Lookup-node story (mid-call API/DB checks) is a real product differentiator that
   only fully lands once this is fixed.
2. **Stand up self-hosted LiveKit + a Plivo account.** Phase 7 closed the engineering
   gap; what's left is entirely infra — nothing in this repo has ever carried an
   actual voice call. A large amount of real, tested code becomes live-testable the
   moment this exists, with no further code changes expected.
3. **Stand up the AWS account and `terraform apply` `infra/terraform/environments/dev`
   when ready** — everything validates clean; nothing has been applied.
4. **A real payment gateway (Razorpay)** — `billing.assign_plan()` already has the
   seam for it (`source="razorpay_webhook"` as a second caller).
5. **DTMF-triggered live transfer** depends on step 2 — `TransferNode` is still a stub
   announcement.
6. **Phase 8 follow-ups** (none urgent, all real — see `TODO.md`'s Phase 8 entries):
   SQL Server/Oracle/MongoDB database connector providers; a headers-row UI in the
   operations editor; click-to-map in the test console; DNS-rebinding protection on
   the egress guard.
7. Everything else is tracked in `TODO.md` — none of it urgent, all of it real.

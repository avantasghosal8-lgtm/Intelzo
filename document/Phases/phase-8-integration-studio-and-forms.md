# Phase 8 — Integration Studio & Forms: Postman-grade API connectors, Database connectors, and a standalone Form Builder

**Written:** 2026-07-05. **Status: PLANNED — not started.** Prepared for review after
Phase 7 shipped; see the Status note at the bottom (house rule: the status note is the
authoritative account of what's built vs. planned).

Companion reading: `phase-3.4-connectors-and-actions.md` (connector foundation),
`phase-7-live-workflow-execution-and-actions.md` §4/§6 (the `api_lookup` node and
`FlowVariable` intake-form work this phase deepens).

---

## 1. Objective

Phase 7 made integrations *real* — a Lookup node can hit a tenant's API mid-call, an
Action node can fire a webhook/email/SMS. Phase 8 makes them *deep enough to sell*.
Three user-named gaps, each confirmed against the current code, plus one adjacent gap
the industry benchmark (§2) surfaced:

1. **API connectors are one-URL, one-shape.** `api_lookup` today
   (`Backend/api/app/connector_adapters.py::ApiLookupAdapter`) is: one URL, GET/POST,
   three auth modes (api_key header / bearer / basic), static headers, a timeout. No
   query-param builder, no URL/path templating, no body modes, no OAuth2, no retries,
   no way to *test* a request from the portal before wiring it into a flow, and
   `response_mapping` only reads **flat top-level keys**
   (`engine.py::_run_lookup` — `if response_field in response`). A tenant whose
   booking API returns `{"data": {"rooms": [{"price": …}]}}` cannot use it at all.
   Target: the workflow a Postman user expects — collections of saved, parameterized
   requests with a live test console.

2. **There is no database connector at all.** Many SMB "check availability / look up
   an order" systems are a MySQL/Postgres/SQL Server/Oracle database, not a REST API.
   Today those tenants are told "build an API in front of your DB first" — a
   non-starter for the target segment. Target: the workflow a SQL Developer user
   expects — connection profiles with test-connection, a schema browser, and saved
   parameterized queries.

3. **Forms only exist buried inside a flow.** The Phase 7 "voice-filled intake form"
   is `FlowVariable` rows edited in Flow Studio's flow-settings dialog — not a
   first-class entity. Types stop at string/number/boolean/select/multiselect: **no
   date, time, email, or phone**, which are precisely the fields every booking flow
   collects; no validation rules; no reuse across flows; nothing a non-technical
   owner would recognize as "creating a form". Target: a standalone **Forms** page
   where a tenant builds a typed form once and attaches it to any flow.

4. **(From the benchmark)** Competitors extract structured data from *every*
   conversation, not only workflow-type flows (ElevenLabs "Data collection", Retell
   post-call analysis). Phase 7 explicitly deferred "post-call LLM extraction
   backfill" — Phase 8 closes it by reusing forms as the extraction schema (§6),
   so prompt-type flows get typed captures too.

Everything in this phase is buildable and verifiable **without live telephony/LiveKit
infra** — consistent with the project's standing constraint. Nothing here touches the
open LLM-TTFT issue (HANDOVER §3), but §9 accounts for the latency interaction.

---

## 2. Industry benchmark — where Intelzo stands

Surveyed (docs + 2026 comparison literature): **Vapi, Retell AI, Synthflow, Bland,
ElevenLabs Agents**, and India-focused **Gnani.ai, Exotel, Bolna**. Summary of what
the mainstream platforms have, against this repo:

| Capability | Industry norm (who) | Intelzo today | Phase 8? |
|---|---|---|---|
| Custom API tools with methods/headers/body/retries/async + per-state spoken messages | Vapi "API Request" tool, Retell custom functions | `api_lookup`: GET/POST, 3 auth modes, flat mapping | **Yes — §3** |
| OAuth2 client-credentials auth to tenant systems | Vapi/Retell tool auth | Not supported | **Yes — §3** |
| Test console for tools before production | Vapi dashboard test, Retell playground | None (create blind, debug via ActionRun rows) | **Yes — §3/§4** |
| Direct database connectors (SQL) | Rare — differentiator territory (a few niche platforms; most force webhooks/Zapier) | None | **Yes — §4** |
| Typed data collection / structured extraction from every call | ElevenLabs Data collection, Retell post-call analysis | Workflow flows only (Phase 7 captures); prompt flows get summary/sentiment/tags but no typed fields | **Yes — §5/§6** |
| Reusable form/schema entity with date/time/email/phone types | Voiceflow capture steps; ElevenLabs data-collection schemas | 5 primitive types, flow-embedded only | **Yes — §5** |
| Simulation/eval test suites for agents | Retell simulation testing (rare, praised) | Text simulator (manual, one session at a time) | No — phase-9 candidate |
| Batch outbound campaigns (CSV → calls) | Retell batch calling, Bland campaigns | `POST /outbound-calls` (single, capped) | No — needs live telephony first |
| Voicemail detection, IVR/DTMF navigation | Retell/Vapi | DTMF received+logged only | No — infra-gated (TODO.md) |
| Cross-call agent memory (returning caller) | Synthflow "Agent Memory" | None | No — phase-9 candidate |
| MCP-based tool use | Vapi, Exotel (July 2026 launch) | None | No — watch; revisit once tool layer (this phase) is solid |
| Compliance certifications (SOC 2, HIPAA; for India: DPDP) | Retell all-plans, Vapi paid add-on | Engineering controls exist (RLS, audit log, encryption, PII in transcripts unredacted) | No — business track, not engineering |
| Multilingual Indian-language voice | Gnani, Bolna, Exotel | Core product (Sarvam) | Already have |
| Visual flow builder + templates + KB + call intelligence + billing | Synthflow-class feature set | Built (Phases 3.x–7) | Already have |

Read of the table: Intelzo's *breadth* (flow studio, KB, telephony code, billing,
observability, multi-tenant RLS) is already at or past the SMB-platform class. The
gaps that block production sales are **integration depth** (rows 1–4) and
**data capture ergonomics** (rows 5–6) — exactly the user-named items. The DB
connector row is the one place Phase 8 goes *beyond* the mainstream platforms rather
than catching up; for the India SMB segment (PMS/POS systems with a database and no
API), that is a real differentiator.

---

## 3. API Connector Studio — Postman-grade `api_lookup`

### (a) Model: connector = workspace, operations = saved requests

Today one `api_lookup` connector is one hardcoded request. Restructure (inside the
existing `config` JSON — no new table):

```jsonc
{
  "base_url": "https://pms.example.com",
  "default_headers": {"X-Client": "intelzo"},        // templated, merged per-op
  "auth": { … §3b … },
  "operations": [
    {
      "name": "check_availability",                    // referenced by LookupNode
      "method": "GET",                                 // GET/POST/PUT/PATCH/DELETE
      "path": "/v1/rooms/{{room_type}}/availability",  // {{var}} path templating
      "query": [{"key": "date", "value": "{{date}}"}], // templated KV rows
      "headers": [],                                    // per-op override/add
      "body_mode": "none",                             // none|json|form|raw
      "body": {},                                       // templated per mode
      "timeout_seconds": 5,
      "retry": {"attempts": 2, "backoff_seconds": 1}   // 5xx/timeout only, never 4xx
    }
  ]
}
```

- **Backwards compatible:** a connector with no `operations` key behaves exactly as
  today (the legacy single-URL shape is internally treated as one operation named
  `default`). No migration required; existing Phase 7 connectors keep working.
- `LookupNode` (and Action nodes using this connector) gain an optional
  `operation: str = "default"` field in `packages/schemas` — additive, old flows parse.
- Templating uses the engine's existing `render_template` ({{var}} from flow
  variables) — same mental model as Lookup's `request_template` today.

### (b) Auth: add the two missing modes that block real integrations

Keep none/api_key/bearer/basic. Add:
- **`api_key` in query param** (`auth_in: "header" | "query"`) — half the SMB-facing
  APIs in the wild (including many Indian PMS/booking vendors) key on `?api_key=`.
- **`oauth2_client_credentials`**: token URL + client id/secret (Fernet-encrypted like
  all credentials) + scopes. Token cached in Redis per connector, refreshed before
  expiry, never persisted to Postgres. This is the mode Zoho/Salesforce-class systems
  need.

### (c) Nested response mapping

`response_mapping` keys become dot/bracket paths resolved by a small path walker in
`packages/flow-engine` (no new dependency): `data.rooms[0].price → price_var`.
Bare keys keep working (a bare key *is* a single-segment path), so every existing
flow parses and behaves identically. Also expose two synthetic fields:
`_status_code` and `_row/_item count` where the response is a list.

### (d) The test console — the actual "Postman" part

New backend endpoint `POST /connectors/{id}/test` (tenant-scoped, audit-logged,
rate-limited): body = operation name + sample variable values. Returns the **rendered
request** (URL, headers with credential values redacted, body), response status,
headers, body (truncated), and latency ms. The portal connector editor gets a
right-hand test pane: fill sample variables → Send → inspect → **click any response
field to add it to a response-mapping draft** (copy-paste-free mapping, the single
best UX idea to steal from Postman).

### (e) cURL import

"Import from cURL" textarea in the create-connector dialog: parse method/URL/headers/
body out of a pasted `curl` command into an operation. Cheap to build (pure string
parsing, well-bounded), huge onboarding win — every API vendor's docs have a cURL
example. OpenAPI-spec import is explicitly a stretch goal, not core scope.

### (f) SSRF guard (new obligation created by this section)

Arbitrary tenant-supplied URLs + a portal-triggered test console = SSRF surface.
Central egress guard in the adapter layer: resolve the host, reject private/link-local
/metadata ranges (RFC1918, 169.254.0.0/16, ::1, …) **by default**, overridable by a
platform-admin allowlist setting (self-hosted deployments legitimately point at
private APIs). Applies to `webhook` and `api_lookup` alike, and to §4's DB hosts.

---

## 4. Database Connector Studio — SQL-Developer-grade

### (a) New connector type `database`

One new adapter class per provider behind the same `ADAPTERS` registry seam
(additive, like `api_lookup` was):

| Provider | Driver | Notes |
|---|---|---|
| `postgres` | `asyncpg` | First-class (already in stack) |
| `mysql` | `asyncmy` | First-class — the most common Indian SMB backend |
| `sqlserver` | `pytds`/`aioodbc` | Same interface, second wave within the phase |
| `oracle` | `python-oracledb` **thin mode** | No Instant Client install needed — pure-python connect, which is what makes Oracle feasible self-hosted |
| `mongodb` | `motor` | Stretch goal only — different query model (find filter as JSON), include only if the SQL four land early |

Connection config: host, port, database, username, TLS mode, connect timeout,
statement timeout (default 5s), `max_rows` cap (default 50), `read_only: true`
default. Password in the existing Fernet-encrypted `credentials` field.

### (b) SQL-Developer affordances in the portal

- **Test connection** button on save → `POST /connectors/{id}/test` (same endpoint
  family as §3d; for DB connectors it runs `SELECT 1` and returns server version +
  round-trip ms).
- **Schema browser**: `GET /connectors/{id}/db/schema` → tables → columns/types,
  read from `information_schema` (per-provider query), cached in Redis (10 min),
  rendered as the familiar collapsible tree. This is what makes query-writing
  self-serve instead of a support ticket.
- **Query console**: run a saved query with sample bind values against the live
  connection, see rows (capped) + latency — the DB twin of §3d's test pane.
  Audit-logged like every test run.

### (c) Saved queries = the operations analog

```jsonc
{
  "provider": "mysql",
  "host": "…", "port": 3306, "database": "pms", "read_only": true,
  "queries": [
    {
      "name": "check_availability",
      "sql": "SELECT room_type, price, available FROM rooms WHERE date = :date AND capacity >= :party_size",
      "params": ["date", "party_size"],     // bound from flow variables — never interpolated
      "is_write": false
    }
  ]
}
```

**Security is non-negotiable here:**
- Named bind parameters only (`:date`), bound through the driver. String
  interpolation of variables into SQL is structurally impossible — the engine hands
  the adapter `(sql, params_dict)`, nothing else.
- Single statement enforced (reject `;` outside string literals at save *and*
  execute time); `SELECT`-only enforced server-side unless the connector has an
  explicit `allow_writes: true` **and** the query is flagged `is_write` — and write
  queries are usable **only from Action nodes** (fire-and-forget, post-decision),
  never from a Lookup mid-conversation.
- Session forced read-only where the provider supports it (`SET TRANSACTION READ
  ONLY` / `ApplicationIntent=ReadOnly`) whenever `read_only` is set.
- Per-connector connection pool, small max (2–3), idle-evicted — one slow tenant DB
  can't starve the API process. The Phase 7 rule carries over verbatim: the lookup
  timeout wraps only the adapter's network/DB call, never the surrounding Postgres
  transaction on our side.
- Docs page for tenants: "create a read-only DB user for Intelzo" per provider —
  least-privilege as guidance, enforced defaults as backstop.

### (d) Flow integration

`LookupNode` works unchanged: `connector_id` may now point at a `database` connector,
`operation` names the saved query, `request_template` supplies bind values,
`response_mapping` maps **first-row columns** (plus synthetic `_row_count`) into flow
variables. The simulator exercises it exactly like `api_lookup` — a tenant's preview
matches what a caller gets, same as Phase 7's rule.

---

## 5. Form Builder — standalone, typed, reusable

### (a) A first-class `forms` entity

New `forms` table (RLS, standard tenant scoping): `id`, `tenant_id`, `name`,
`description`, `fields` (JSONB), timestamps. Fields are an ordered list of extended
`FlowVariable`-shaped objects (§5b). Forms are *referenced* by flows but *embedded*
at resolve time: when a flow with an attached form is published/resolved,
`RuntimeConfig` carries the **field-list snapshot** — preserving the architecture
rule that the agent never queries Postgres itself, and preserving Phase 7's
capture-version pinning semantics (a capture records what was actually asked).

### (b) Field types and validation — the `FlowVariable` extension

`type` gains: **`date`, `time`, `datetime`, `email`, `phone`** (all additive
literals — every existing flow parses unchanged). New optional validation fields:

- `required` (exists), `confirm: bool` — agent reads the value back and asks the
  caller to confirm before accepting (the voice-UX answer to typo-prone fields like
  phone/email).
- number: `min`/`max`. string: `pattern` (regex, validated server-side with a
  compile check + length cap). date/datetime: `allow_past`/`allow_future` flags
  (bookings almost always want `allow_past: false`).

**Normalization is the engine's job, voice-first:** the LLM extraction prompt (the
existing type-aware capture loop from Phase 7 §6b, extended) is instructed to emit
ISO-8601 for date/time/datetime ("August twentieth" → `2026-08-20`, resolving
relative phrases against the call's timezone/date from `RuntimeConfig`), E.164 with
default country `IN` for phone, lowercase-trimmed for email. `packages/flow-engine`
then *validates* the normalized value (real calendar date, `phonenumbers`-style
E.164 shape, RFC-ish email) and re-prompts on failure — validation lives in engine
code, not in LLM trust.

### (c) Portal

- New sidebar page **Forms**: list (name, field count, used-by-N-flows, captures
  count) + builder — ordered field rows (name, label, type picker, required,
  options editor for select types, validation controls per type), drag reorder,
  and a live preview pane showing the form as both "what the agent will ask"
  (field-by-field prompt order) and a rendered web-form-style summary.
- **Flow Studio**: conversation nodes get "Attach form" (picker) as the promoted
  path; the node's `collect` list derives from the form's field names (shown
  read-only with an "edit in Forms" link). Ad-hoc per-flow variables keep working
  unchanged — forms are additive, not a migration.
- **Captures**: `call_captures` gains nullable `form_id` + `source`
  (`in_call` | `post_call`, §6). Forms page links to a per-form captures view +
  CSV export (the existing per-flow export generalized).

---

## 6. Post-call structured extraction — forms close Phase 7's deferred item

For **prompt-type flows** (and any call that ended without completing an in-call
form), a tenant can attach a form to the flow as an *extraction schema*: at call end,
`app/call_analysis.py`'s existing inline analysis (same request, same no-worker
decision as Phase 3.5) gains a second LLM task — extract the form's typed fields
from the transcript, validate/normalize through the same engine validation code as
§5b, write a `call_captures` row with `source="post_call"`. Gated 501-safe on the
Sarvam key exactly like summary/sentiment today; failures recorded, never blocking
the call-end report. This is the ElevenLabs-"Data collection"-class capability from
§2's table, and it closes Phase 7's explicitly deferred "post-call LLM extraction
backfill".

---

## 7. Data model / schema changes

| Where | Change | Compat |
|---|---|---|
| `packages/schemas` `FlowVariable` | +`date`/`time`/`datetime`/`email`/`phone` literals; +`confirm`, `min`, `max`, `pattern`, `allow_past`, `allow_future` | Additive; defaults preserve old behavior |
| `packages/schemas` `LookupNode` | +`operation: str = "default"` | Additive |
| `packages/schemas` `RuntimeConfig` | +embedded form snapshot (`forms: list[FormSnapshot]` keyed from flow) | Additive |
| `Backend/api` `forms` table | New, RLS | New |
| `Backend/api` `call_captures` | +`form_id` (nullable FK), +`source` (default `in_call`) | Additive migration |
| `connectors.config` JSON | `operations`/`queries`/`auth` extensions; new `database` connector type | Legacy shapes still valid; no data migration |
| Redis | OAuth2 token cache; schema-browser cache | New keys only |

No new tables for operations/queries (they live in `config` JSON, consistent with the
existing connector design). No changes to `flow_groups`/publish semantics.

---

## 8. Technical tasks (build order)

1. **`packages/schemas`** — FlowVariable/LookupNode/RuntimeConfig extensions + tests.
2. **`packages/flow-engine`** — nested response-mapping path walker; typed
   validation/normalization for the five new field types; `confirm` read-back step;
   bind-params handoff shape for DB lookups. (All offline-testable.)
3. **`Backend/api` connectors** — egress/SSRF guard; `api_lookup` operations +
   query-param/OAuth2 auth + retries; `database` adapters (postgres, mysql first;
   sqlserver, oracle-thin second); `POST /connectors/{id}/test`;
   `GET /connectors/{id}/db/schema`; cURL-import parser endpoint. Audit-log all
   test executions.
4. **`Backend/api` forms** — `forms` CRUD + RLS + migration; `call_captures`
   migration; resolve-time form embedding into `RuntimeConfig`; post-call extraction
   in `call_analysis.py`; captures-by-form export.
5. **`UI/portal`** — Forms page + builder; connector studio (operations editor,
   test console with click-to-map); DB connector UI (connection form,
   test-connection, schema tree, query console); Flow Studio attach-form +
   operation/query pickers on Lookup nodes.
6. **Seed + templates** — extend `scripts/seed.py` with a demo form + a
   `database` connector against the dev Postgres itself (self-contained, live-
   testable with zero external accounts); upgrade one vertical template (resort)
   to use a form + DB lookup end-to-end.
7. **Verification pass** — full test suites + portal build + Playwright browser
   pass against real backend (house rule: browser-verified, not just written).

Sequencing note: 1→2 are prerequisites for everything; 3 and 4 are independent of
each other; 5 lands per-feature behind its backend; 6–7 close the phase.

---

## 9. Security & latency risks

- **SSRF** (§3f) — new, real, addressed centrally before the test console ships.
- **SQL injection** — structurally excluded by bind-only params + single-statement +
  SELECT-only defaults (§4c). The test/query console is the risky surface: it runs
  with the same enforcement, no "raw SQL scratchpad" in v1.
- **Credential exposure** — test console responses redact auth headers/passwords;
  credentials remain write-only in the API (existing pattern).
- **Latency** — every new in-call capability here is *synchronous work per turn* on
  top of the unresolved 4–13s LLM TTFT (HANDOVER §3). Phase 8 does not worsen the
  default path (lookups are opt-in per node, same as Phase 7), but the pitch of
  "DB lookup mid-call" only works as a product once TTFT is fixed. The phase is
  still worth building now — the simulator, post-call extraction, and forms are
  latency-independent — but this dependency belongs in the sales-readiness call.
- **Tenant DB outages** — pool caps + timeouts (§4c) keep a dead tenant DB from
  degrading the API process for other tenants; `on_error` on Lookup nodes remains
  mandatory.

---

## 10. Testing & validation

- Unit: schemas (new literals/validators), flow-engine (path walker, each new type's
  validation + re-prompt + confirm loop), cURL parser, SSRF guard table, SQL
  statement-guard (single-statement/SELECT-only/bind enforcement).
- Adapters: postgres adapter tested against the **existing dev Postgres container**
  (real driver, real DB, no new infra); mysql via a compose service added to the
  test stack; sqlserver/oracle behind interface-level fakes + one manual live check
  documented (no licenses in this environment — mark in status note honestly).
- Backend: forms CRUD + RLS isolation (extend the RLS suite — house rule),
  connector test endpoints, post-call extraction (mock LLM), captures export.
- Portal: `npm run build` + Playwright pass: create a DB connector against dev
  Postgres → browse schema → save query → test-run it → build a form → attach to a
  flow → simulate → see a typed capture with a real date/phone value.

## 11. Exit criteria

1. A tenant can, in the portal alone: paste a cURL command → get a working API
   connector → test it live → map a **nested** response field → use it in a Lookup
   node → see the right value spoken in the simulator.
2. A tenant can connect a Postgres/MySQL database, browse its schema, save a
   parameterized SELECT, test it, and drive a Lookup node from it — with writes
   impossible unless explicitly enabled, and injection structurally impossible.
3. A tenant can build a form with date/phone/email fields on the Forms page, attach
   it to a flow, and captures arrive typed, normalized (ISO dates, E.164 phones),
   validated, and exportable — from workflow flows in-call and from prompt flows
   post-call.
4. All existing flows/connectors/captures work unchanged (zero-migration compat
   proven by the existing test corpus passing untouched).
5. Full suites green, portal build clean, Playwright pass done (house standard).

## 12. Explicitly out of scope (phase-9 candidates, in rough value order)

1. **Simulation/eval test suites** (Retell-class scenario batteries against flows).
2. **Batch outbound campaigns** (CSV → calls) — blocked on live telephony infra anyway.
3. **Cross-call agent memory** (returning-caller context, Synthflow-class).
4. **MCP tool support** (Vapi/Exotel direction; revisit once this phase's tool layer settles).
5. **OpenAPI-spec import** (cURL import ships; full spec import is the stretch).
6. **Google/Microsoft Calendar OAuth push** (`.ics`-over-email remains the default).
7. **MongoDB connector** (stretch within the phase at best).
8. **Compliance certifications** (SOC 2 / DPDP readiness) — business track; the
   engineering posture (RLS, audit, encryption) already exists, PII redaction in
   transcripts would be its first engineering work item.
9. **Web-rendered forms** (sharing a form as a fillable web page) — the entity
   design (§5a) deliberately doesn't preclude it.

---

## Status note

**2026-07-05 — PLANNED, nothing built.** This document is the Phase 8 plan prepared
at the end of the Phase 7 session, grounded in (a) a code audit of
`connector_adapters.py`, `packages/schemas/runtime_config.py`,
`flow-engine/engine.py`'s flat response-mapping, and the portal's connector/variable
editors, and (b) a July-2026 industry survey (Vapi, Retell, Synthflow, Bland,
ElevenLabs; Gnani/Exotel/Bolna for India) — see §2's table. Awaiting user review
before any implementation. No code, schema, or migration changes have been made for
this phase.

**2026-07-06 — BUILT**, per explicit instruction to implement now rather than wait
for review. Everything in §3–§7 shipped substantially as designed, with two
deliberate deviations from this plan and a handful of scope trims — both called out
below and in `TODO.md`'s Phase 8 entry (the authoritative burn-down list).

**Deviations from this plan, deliberate:**
- **§6's "RuntimeConfig gains embedded form snapshots" was NOT built.** Attaching a
  Form to a flow instead copies its `fields` into the flow's own `variables` array
  (and the node's `collect` list) at attach time, client-side in the portal. This is
  simpler, needed no `RuntimeConfig`/schema-package change at all, and preserves the
  architecture's existing invariant better than the original plan would have: the
  agent only ever needs to understand `FlowVariable`, never a second "form" concept.
  Forms exist purely as a portal-side authoring/reuse convenience over the same
  primitive the engine already had.
- **Database connection pooling (§4c) was simplified to a fresh connection per
  call**, not a small persistent pool. Same "no background worker" trade-off this
  project already makes elsewhere (Knowledge Base's inline processing, Phase 5's
  no-retry usage dispatch) — correct and safe, just not latency-optimized. Tracked
  in `TODO.md`.

**Scope trims (all tracked as `TODO.md` Pending items, not silently dropped):**
SQL Server/Oracle/MongoDB providers (Postgres + MySQL only — `_PROVIDER_HANDLERS`
is the open seam); no per-operation headers-row UI in the operations editor
(fully supported server-side, just not exposed in that panel yet); no
click-to-map micro-interaction in the test console (the response viewer and the
mapping both work, just not wired together yet); no DNS-rebinding protection on
the egress guard (documented limitation in `egress_guard.py`'s own docstring);
no "used by N flows" count on the Forms list.

**Two real, pre-existing bugs found and fixed live during this session's own
browser verification** (not just written and assumed correct — see `TODO.md`'s
Phase 8 entry for the full description): `DELETE /connectors/{id}` 500'd instead
of a clean 409 for any connector with prior run history (now fixed to match
`voice_configs.py`'s existing pattern); `call_analysis.py`'s LLM call had no
`try/except` despite the module's own docstring promising fail-silent behavior
(now fixed, shared by both the pre-existing summary/sentiment task and the new
extraction task).

**Verified, not just written:** 115 new tests green — `packages/schemas` 10→18,
`packages/flow-engine` 47→64 (including the confirm-loop and nested-response-path
logic), `Backend/api` 303→393 (the database-connector tests ran for real against
both a live Postgres and a live MySQL 8 container — bind-parameter SQL-injection
safety was proven empirically, not just asserted). `AI/agent`'s existing 7 tests
still pass unchanged. Portal `npm run build` clean. Browser-verified live against
the real running backend: created a real database connector against this
environment's own dev Postgres, authored/saved/ran a bind-parameterized query
through the live schema browser and test console, and built a Form with
`date`/`email` fields confirming the type-specific validation UI renders
correctly. `scripts/seed.py` now seeds a real "Booking intake" Form and a real
`database` connector against this environment's own Postgres — self-contained,
zero external accounts, live-testable out of the box (once
`EGRESS_GUARD_ALLOW_PRIVATE_NETWORK=true` is set locally, since loopback is
blocked by default — see `egress_guard.py`).

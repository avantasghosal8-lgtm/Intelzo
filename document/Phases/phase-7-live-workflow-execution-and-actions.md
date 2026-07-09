# Phase 7 — Live Workflow Execution, In-Call Tools & Connector-Driven Actions

> Builds on Phase 3.2 (Flow Studio), 3.3 (Knowledge Base), 3.4 (Connectors &
> Actions) — all three shipped real, tested systems that a live phone/web call
> still cannot reach. This phase closes that specific gap. Not to be confused
> with TODO.md's "Phase 7 — TODO burn-down" entry (2026-07-05): that was an
> unplanned backlog-burn-down pass with no phase doc of its own by design (see
> its own entry: "not a planned feature phase"). This is the first real
> numbered phase after it.

## 1. Objective

Today, every live call — any tenant, any industry — runs one of two things:
a static system prompt (`type: "prompt"`), or a crash. `AI/agent/src/agent.py`
raises `NotImplementedError` the instant a tenant's flow is `type: "workflow"`.
The visual flow builder, the knowledge base, and the connector framework are
all real and tested — none of them are reachable from an actual phone call.

Phase 7 makes the flow a caller experiences the same flow a tenant built in
Flow Studio: real knowledge-grounded answers, a real real-time availability
check against a tenant's own system ("do you have a room for 2 on August
20th?"), a real calendar invite after a booking, and real mid-call
notifications — not just a text-simulated preview in the portal.

Five deliberately "easy" vertical templates (§7) prove this generalizes
across industries rather than one hand-tuned demo — each with its own
voice-filled intake form (§6), because "which fields does this business
capture per call" is exactly as tenant-specific as the flow itself.

**Explicitly out of scope this phase** (tracked already in `TODO.md`, not
duplicated here):
- Fixing the underlying LLM time-to-first-token issue (HANDOVER.md §4,
  4–13s vs. a <1.5s budget). Phase 7 makes this worse, not better, unless
  the mitigations in §10 are actually built alongside — this phase raises
  the stakes on that decision, it doesn't resolve it.
- Live PSTN call-testing (needs a real Plivo account + running LiveKit
  server — an infra gap this phase doesn't touch).
- DTMF-triggered live transfer, self-service tenant onboarding, and
  repeating line-item capture (an open-ended cart of qty × item ×
  modifiers, i.e. real restaurant order-taking) — pre-existing gaps,
  unaffected by this phase. Note the distinction from §6: bounded
  multi-select fields ("pick any of these seven days") *are* in scope;
  open-ended repeating groups are not.
- Live push to Google/Microsoft Calendar via OAuth. Phase 7 ships calendar
  invites as real `.ics` files over the existing email connector — zero new
  vendor auth, works today. A `calendar_api` connector type is a fast-follow
  gated on a tenant completing an OAuth consent flow, a product/legal seam
  like Razorpay in Phase 5, not an engineering one.

---

## 2. Live workflow execution in `AI/agent` (the core unlock)

Everything else in this phase is inert without this piece.

`AgentSession`/`Agent` is fundamentally an LLM-driven turn loop: STT feeds a
chat-completion call, the model's reply goes to TTS. That's the right shape
for a `prompt`-type flow. It is the wrong shape for a `workflow`-type flow,
which needs to run `packages/flow-engine`'s existing turn-based `Engine` —
deterministic node transitions, with the LLM consulted only for open replies
and intent classification (the "LLM inside guardrails" design already
documented in `engine.py`).

**Design:** a new `WorkflowAssistant`, selected alongside the existing
`Assistant` by `cfg.flow.type`, following the exact pattern `agent.py`
already uses to bypass the LLM turn loop for the greeting today
(`session.say(_flow_greeting(cfg.flow))` speaks the configured greeting
verbatim, no LLM call) — just applied to every turn, not only the first:

- On STT final transcript (`session.on("user_input_transcribed", ...)`
  where `is_final`), call `Engine.step(state, text)` and speak the result
  via `session.say(...)`, instead of letting `AgentSession`'s own LLM loop
  generate a reply.
- `EngineState` lives as a local variable for the job's lifetime — a live
  call is one process's one job, so there is no cross-request handoff to
  round-trip through Redis the way the HTTP simulator does between turns
  (`Backend/api/app/routers/call_flows.py::simulate_call_flow`). That
  Redis-session pattern is specific to being stateless between separate
  HTTP requests; it doesn't apply here.
- New `LiveLLM` adapter in `AI/agent` implementing `Engine`'s existing
  `LLMClient` protocol (`async def complete(*, system, messages) -> str`),
  wrapping the same `llm_instance` `build_pipeline()` already builds
  (`sarvam.LLM`) — the simulator's own equivalent (`SarvamLLM` in
  Backend/api) is a different, already-precedented implementation of the
  identical protocol. No changes needed inside `packages/flow-engine`
  itself; it already has the exact seam this needs.
- `_flow_system_prompt`/`_flow_greeting`'s `NotImplementedError` branches
  are deleted once `WorkflowAssistant` exists — they were a deliberate
  "fail loudly instead of an AttributeError" placeholder for exactly this
  work, per their own docstring.

---

## 3. Knowledge node — real search, live

`Engine`'s Knowledge-node handling always takes `fallback` today — a
documented stub ("no knowledge base yet"). Give `Engine` an optional
`KnowledgeSearcher` callable (same `Protocol`-based seam style as
`LLMClient`): when set, a Knowledge node calls it with the node's
`collections` + the caller's last utterance, gets back ranked chunks, and
either folds matched text into the next conversation node's system prompt as
grounding context, or falls through to `fallback` when nothing clears a
relevance floor.

- New service-token-authed `POST /internal/kb-search` in Backend/api — the
  same `ts_rank`/`tsvector` query `POST /kb/search` already runs, extracted
  into a shared helper both routes call, so there's exactly one search
  implementation, not two. The agent reaches it over the same
  `BackendClient` it already uses for usage/call reporting — it never
  touches Postgres directly, same boundary as everything else the agent
  does today.
- Hard 2s timeout. On timeout or error, treat it identically to "nothing
  found" (the existing `fallback` path) — a knowledge lookup failure must
  degrade gracefully into the flow the tenant already designed for "no
  match," never leave the caller in silence.

---

## 4. A new node kind: real-time API Lookup

The concrete ask this answers: *"Do you have room availability for August
20th for 2 adults?" — a real API is hit to check that, mid-call, with
whatever auth the tenant's system needs.* This doesn't fit any existing node
— `ActionNode` is fire-and-forget with no way to get an answer back into the
conversation. It needs a new kind.

**`packages/schemas`** — new `LookupNode`:

```python
class LookupNode(BaseModel):
    id: str
    kind: Literal["lookup"] = "lookup"
    connector_id: str
    request_template: dict[str, Any]      # {{var}}-rendered from collected variables
    response_mapping: dict[str, str]      # response field -> flow variable name
    to: str                               # success path
    on_error: str                         # timeout/4xx/5xx path — required, not optional
    position: NodePosition = Field(default_factory=NodePosition)
```

Added to the `WorkflowNode` discriminated union alongside the existing seven
kinds. `request_template` reuses `engine.py`'s existing `render_template()` —
no new templating mechanism.

**New connector type `api_lookup`** in
`Backend/api/app/connector_adapters.py`, implementing the exact
`ConnectorAdapter` protocol every other adapter already implements
(`send(config, credentials, payload) -> RunResult`) — additive to the
`ADAPTERS` registry, not a new credentials mechanism. Supports GET or POST,
and three configurable auth modes against the connector's existing encrypted
`credentials` field: API-key header, Bearer token, HTTP Basic — the same
field `sms`/`whatsapp`/`email_smtp` already store their own credentials in.
This matches the framing that started this phase: the auth mechanism already
exists in Connectors, this is a new adapter type reusing it, not new
plumbing.

**New service-token-authed `POST /internal/actions/lookup`** — synchronous
request/response, unlike the existing fire-and-forget `_dispatch` used by
post-call automations. Calls the connector, applies `response_mapping`,
returns the extracted variables to the agent, and records an `ActionRun` row
with `trigger="in_call"` — a value the `ActionRun` model has documented as
valid since Phase 3.4 (`trigger: Mapped[str]  # in_call|automation|test`)
but that nothing has ever actually produced until now.

**Worked example (resort room availability):** a Lookup node renders
`{"date": "{{preferred_date}}", "adults": "{{party_size}}"}` against the
tenant's own PMS API, maps the JSON response's `available`/`rate` fields
into flow variables `room_available` / `nightly_rate`, and a Decision node
immediately after routes on `room_available` to a booking path or a
"fully booked — want the waitlist?" path.

**Latency guard**, same shape as §3: a default 3s timeout (tenant-configurable
per connector, capped by a hard ceiling so a misconfigured integration can't
hang a call indefinitely), a spoken filler line via `session.say()` fired
*before* the lookup is awaited ("One moment, let me check that…"), and
`on_error` is a required field on the node — a flow author cannot publish a
Lookup node without an explicit fallback path.

---

## 5. Action node — real dispatch, live, plus calendar invites

Action nodes are dry-run only today: the rendered payload is written to the
trace, nothing is ever sent (`packages/flow-engine/src/intelzo_flow_engine/engine.py`'s
own comment: *"Live in-call dispatch is a real integration point, not built
yet"*). New service-token-authed **`POST /internal/actions/dispatch`**
(fire-and-forget, same shape as the existing post-call automation path) lets
a live call's Action node actually send. This reuses the exact
`_dispatch`/`ADAPTERS` machinery `Backend/api/app/routers/connectors.py`
already has — extracted into one shared function with three callers instead
of duplicated: the tenant-JWT `POST /connectors/{id}/test` route, the
existing post-call automation path (`_run_automations_for_call` in
`internal.py`), and this new internal route.

**Calendar invites**, layered on the existing `email_smtp` connector rather
than a new connector type: a new action payload shape, `calendar_invite`,
where Backend/api generates a real `.ics` file (`icalendar` library, one new
dependency) from the action's templated fields — summary, start/end,
location, the attendee email a conversation node already collected — and
sends it as an SMTP attachment through the connector the tenant already has
configured. No new vendor integration, no OAuth: every mainstream mail
client (Gmail, Outlook, Apple Mail) already recognizes a `.ics` attachment as
"Add to calendar." This is the default confirmation step for every one of
the five templates in §7 that end in a booking.

---

## 6. Structured caller-data capture — the voice-filled intake form

Every vertical wants different fields from a call, in arbitrary type
combinations: a chess academy wants the child's name (text), age (number),
"played before?" (yes/no), preferred days (multi-select), and skill level
(single-select/radio); a clinic wants patient name, department, new-patient
and insurance yes/nos; a resort wants dates, occupancy numbers, room type,
add-ons. The right mental model is a **work intake form filled in by
voice** — the platform cannot ship a fixed column set per industry, so the
field list is tenant-authored configuration, exactly like the flow itself.

### How the industry handles this

Two established patterns, and Phase 7 is deliberately their combination:

- **Voice-AI platforms** (Vapi, Retell, Bland): each assistant carries a
  typed field schema (JSON-Schema-shaped — string/number/boolean/enum);
  values are extracted by the LLM, in-call via tool-call parameters and/or
  in a post-call extraction pass over the transcript, then stored against
  the call record and pushed onward via webhooks. The schema is per-customer
  *config*, never code.
- **Multi-tenant SaaS custom fields** (CRMs and form builders — HubSpot,
  Salesforce, Typeform): "metadata-driven" storage. Field *definitions*
  live as versioned configuration; each *submission* is one JSON document,
  validated against the definitions at write time. The two alternatives are
  both dead ends at multi-tenant scale: EAV (one row per field per
  submission — join explosion, no type safety, the acknowledged legacy
  pattern) and per-tenant `ALTER TABLE` (a non-starter in shared
  RLS-isolated Postgres). Postgres JSONB, with a GIN index only if querying
  inside the document ever becomes necessary, is the modern default.
- **The versioning rule both worlds share:** a submission pins the
  definition version it was captured against, so a tenant editing their
  form later never corrupts the interpretation of old submissions.

Intelzo already has most of this by accident of good design: flow variables
are typed, tenant-authored, and live inside `flow_json` — which is already
versioned JSONB (`call_flows.version` + `flow_group_id` lineage). What's
missing is choice types, code-side validation, and anywhere for the values
to *land* after a live call. Four pieces:

### (a) Definitions — extend `FlowVariable`, no new storage

```python
class FlowVariable(BaseModel):
    name: str
    type: Literal["string", "number", "boolean", "select", "multiselect"] = "string"
    label: str = ""                    # portal display name ("Skill level")
    description: str = ""
    required: bool = False
    options: list[str] = Field(default_factory=list)   # select/multiselect only
```

`select` is the radio shape (exactly one of `options`), `multiselect` the
checkbox shape (any subset). Fully backward-compatible: every existing
flow's variables parse unchanged (new fields defaulted, new `type` values
additive). The flow validator gains two checks: `options` non-empty for the
two choice types, absent for the other three. Definition storage needs **no
new table** — it's already inside the versioned `flow_json` document.

### (b) Collection — the existing engine loop, made type-aware

`ConversationNode.collect` already drives "keep asking until every named
variable is filled," and the engine's satisfied/advance loop already
re-asks for anything still null. Two extensions, both inside the "LLM
inside guardrails" rule:

- `_llm_turn`'s JSON contract tells the model each field's type and allowed
  options ("skill_level: one of beginner, intermediate, advanced").
- The extracted values are then **validated in code, never trusted**: enum
  membership for `select`, subset-of-options for `multiselect`, coercion
  for number/boolean. An invalid extraction is discarded, the variable
  stays null, the satisfied-check fails, and the node naturally re-asks —
  zero new control flow, the existing loop already handles "not collected
  yet."
- One rendering nicety: `render_template` joins list values with ", " so a
  closing line like "see you {{preferred_days}}!" reads naturally instead
  of interpolating a Python list literal.

### (c) Storage — one new table, `call_captures`

| column | notes |
|---|---|
| `id` | PK |
| `tenant_id` | FK, RLS-scoped like every tenant table |
| `call_id` | FK, **unique** — one submission per call |
| `call_flow_id` | FK — pins the exact published flow *version* whose variable definitions this was captured against |
| `data` | JSONB — `{"customer_name": "Asha", "preferred_days": ["sat", "sun"], ...}` |
| `created_at` | |

The agent reports `EngineState.variables` as one new optional field on the
**existing** call-end report (`PATCH /internal/calls/{id}` /
`InternalCallUpdate`) — no new endpoint. Backend/api re-validates the
document against the pinned flow version's declared variables before insert
(same checks as (b), enforced again at the trust boundary — the agent is a
service, not the source of truth).

Why `call_flow_id` is load-bearing: a `TelephonyEndpoint` points at a
lineage whose published version changes over time, so "which field
definitions was this captured against" is **not derivable later** — it must
be pinned at write time. This is the form-version pattern from the industry
survey above, and it's what makes a tenant freely editable: change the form
tomorrow, yesterday's submissions still render correctly.

Why not the existing `Call.outcome` JSONB: no version pin, no
unique-per-call semantics, and that column is already the landing spot for
outcome tags — overloading it would couple two unrelated write paths.

### (d) Portal — author, review, export

- Flow Studio's variable editor grows a type picker (Text / Number /
  Yes-no / Single choice / Multiple choice), an options editor for the two
  choice types, and the label field — the intake-form builder, in the place
  tenants already edit variables.
- Call detail gets a "Captured details" card rendering `call_captures.data`
  against the pinned version's definitions — labels and option text, not
  raw variable names.
- Per-flow submissions export (`GET /call-flows/{id}/captures/export.csv`),
  the form-builder export model: one export per flow so the column set is
  stable (multiselects joined with ";"). A cross-flow export has no stable
  columns, which is exactly why no form product offers one.
- Post-call automations get captures for free: `_run_automations_for_call`
  already renders `{{...}}` templates from a variables dict — merging
  captured fields into that dict makes "WhatsApp the owner every new
  trial-class lead with name + preferred days" a template edit, not new
  machinery.

**Deferred, deliberately:** a post-call LLM extraction pass over the
transcript (the Retell/Vapi backfill pattern) for values a caller stated
but in-call extraction missed — less urgent than it sounds, because the
shutdown callback reports `EngineState.variables` however the call ends, so
a mid-flow hangup still persists everything collected up to that point.
Also deferred: cross-call contact dedupe/CRM behavior — a capture row is
per-call by design; pushing into a tenant's actual CRM is what the webhook
connector is for.

---

## 7. Five reference verticals

Chosen for a **shared shape** — one structured booking, one availability
check, FAQ grounding, one confirmation — deliberately excluding anything
already flagged as a harder, separate problem: clinic triage/emergency
escalation (needs live transfer, a real Phase-4 gap), full restaurant
order-taking (needs open-ended repeating line items, see §1's out-of-scope
note). Proving the same primitives — typed intake capture (§6) →
Decision → Lookup → Knowledge → Action(calendar invite) → End — cover five
unrelated industries is the actual deliverable here, not five hand-built
demos.

| Vertical | Booking | Lookup node exercises | Intake form (example fields) |
|---|---|---|---|
| Chess / sports academy | Trial-class slot | Batch has an open seat? | child name · age (number) · played before? (yes/no) · preferred days (multi: Mon–Sun) · skill level (select: beginner/intermediate/advanced) |
| Salon & spa | Service appointment | Stylist free at requested time? | name · service (select) · stylist preference (select, incl. "any") · preferred time · first visit? (yes/no) |
| Restaurant | Table reservation (not orders) | Table free for party size/time? | name · party size (number) · date/time · seating (select: indoor/outdoor/any) · dietary notes (multi) |
| Resort / boutique hotel | Room booking enquiry | Room available for date range/occupancy? | name · check-in/out dates · adults + children (numbers) · room type (select) · add-ons (multi: pickup/breakfast/spa) |
| Clinic (non-emergency only) | Appointment slot | Doctor free at requested time? | patient name · department (select) · new patient? (yes/no) · insurance? (yes/no) · preferred slot |

Each vertical also grounds FAQ answers in its own Knowledge collection
(coach bios / service menus / dietary info / amenities / fees &
prep-instructions respectively) — same column as before, folded into prose
to keep the table scannable.

Each ships as a Flow Studio template (same mechanism as the existing
"Appointment Booking" template in `UI/portal/src/lib/flow-defaults.ts` /
`template-gallery-dialog.tsx`) — a tenant in any of these five picks a
template, edits the wording and connects their own connector credentials,
and publishes. No engineering per tenant, matching the platform's existing
promise.

---

## 8. Data model / schema changes

Deliberately minimal — this phase is wiring, not a redesign:

- `packages/schemas`: add `LookupNode` to the `WorkflowNode` union (§4);
  extend `FlowVariable` with `label`, `options`, and the
  `select`/`multiselect` types (§6a) — additive, every existing flow parses
  unchanged.
- **One new table: `call_captures`** (§6c) — added to
  `TENANT_SCOPED_TABLES` so it gets the same generated RLS policy and
  cross-tenant isolation test coverage as every other tenant table.
- `PATCH /internal/calls/{id}` (`InternalCallUpdate`): one new optional
  field, `captured_variables: dict | None`, plus the flow-version id it was
  captured against.
- `Connector.type`: new value `"api_lookup"` — free-text column already,
  no migration needed.
- `ActionRun.trigger`: no schema change — `"in_call"` has been a documented
  valid value since Phase 3.4; this phase is the first thing that actually
  writes it.
- `packages/flow-engine`'s `EngineState` gains no new fields — live mode
  reuses the identical dataclass the simulator uses, and `variables` is
  already a plain dict that holds lists fine.

---

## 9. Technical tasks (build order)

1. `packages/schemas`: add `LookupNode` + the `FlowVariable` extension
   (§6a); extend `packages/flow-engine`'s validator
   (`_node_internal_targets`, `validate_workflow`) to cover both — missing
   `on_error`/`to` targets and reachability for Lookup nodes, plus the
   options-presence rules for choice-typed variables.
2. `packages/flow-engine`: `Engine` gains `KnowledgeSearcher` and
   `LookupExecutor` protocol seams (mirroring `LLMClient`'s shape); wire
   both into `_advance`'s existing Knowledge/Action-adjacent branches;
   type-aware extraction prompts + code-side validation of extracted
   values (§6b); list-aware `render_template`. Add
   `FakeKnowledgeSearcher`/`FakeLookupExecutor` to `testing.py` alongside
   `FakeLLM`, same pattern.
3. `Backend/api`: `api_lookup` adapter in `connector_adapters.py`;
   `icalendar`-based `.ics` generation for the `calendar_invite` action
   payload; extract `_dispatch` into a shared function; new
   `POST /internal/kb-search`, `POST /internal/actions/lookup`,
   `POST /internal/actions/dispatch` (all `require_service_token`, mirroring
   every other `/internal/*` route); `call_captures` migration + RLS +
   capture ingest on the call-end report (§6c) + per-flow captures CSV
   export; merge captured variables into `_run_automations_for_call`'s
   template dict (§6d).
4. `AI/agent`: `WorkflowAssistant` + `LiveLLM`/live `KnowledgeSearcher`/live
   `LookupExecutor` adapters calling the new internal routes via
   `BackendClient`; report `EngineState.variables` on the call-end report;
   delete the `NotImplementedError` branches once wired.
5. `UI/portal`: Lookup node type in the Flow Studio palette/canvas/side-panel
   editor (connector picker, request-template editor, response-mapping
   editor) — same shape as the existing node-panel components for Action/
   Knowledge nodes; the intake-form variable editor (type picker + options
   editor + label, §6d); call-detail "Captured details" card; five new
   templates in `flow-defaults.ts` + `template-gallery-dialog.tsx`.
6. Five vertical templates, each declaring its §7 intake field set, built
   and published against seeded demo connectors (a fake PMS/booking API
   stood up as a throwaway test double, not a real integration with any
   named vendor).

---

## 10. Latency risk & mitigation

This is the single biggest cross-cutting risk this phase introduces, and it
gets its own section rather than a footnote. Every new node type adds a
synchronous network hop mid-turn, stacked on top of an LLM leg already
measured at 4–13s against a <1.5s budget (HANDOVER.md §4). Built carelessly,
Phase 7 makes the worst-known problem in this codebase worse, not better.

Non-negotiable, built alongside each node type, not retrofitted after:

- Hard per-node timeouts (Knowledge 2s, Lookup 3s default/tenant-tunable
  with a hard ceiling).
- A spoken filler line before any node likely to take longer than ~800ms,
  fired before the await, not after — the caller should never experience
  dead air while a tenant's third-party API is slow.
- `on_error` is a required, validated field on every Lookup node — there is
  no way to publish one without an explicit fallback.
- OTel spans on every new node type, reusing Phase 6's existing tracing
  (`intelzo_providers/tracing.py`'s pattern) — a slow tenant-configured
  integration shows up in Grafana the first time it's slow, not the first
  time someone complains.

This phase does not fix the underlying LLM latency issue and should not be
read as a reason to defer that decision further — a flow with a real,
working API lookup that still waits 5–13 seconds on the LLM leg is a
materially *worse* experience than today's already-degraded baseline, not a
neutral one.

---

## 11. Testing & validation

- `packages/flow-engine`: structural validator tests for `LookupNode`
  (unknown targets, missing `on_error`, reachability) and choice-typed
  variables (options required/forbidden by type); engine tests driving
  a Lookup node through `FakeLookupExecutor` (success, timeout, error paths)
  and a Knowledge node through `FakeKnowledgeSearcher` (match, no-match,
  timeout); typed-extraction tests — a `select` value off the options list
  is discarded and the node re-asks, a `multiselect` keeps only valid
  subset members, number/boolean coercion, required-field loop — fully
  offline, no network, matching this package's existing no-network testing
  philosophy.
- `Backend/api`: adapter unit tests for `api_lookup` (mocked HTTP, all three
  auth modes); `.ics` generation test (a real calendar file, parsed back and
  asserted, not just "didn't crash"); route tests for the three new
  `/internal/*` endpoints (service-token required, tenant-isolated, same
  RLS-adjacent checks every other tenant-scoped internal route gets);
  capture ingest tests — a valid submission persists, an off-schema one
  (unknown field, off-list select value, missing required) is rejected,
  one-per-call uniqueness holds, `call_captures` passes the RLS isolation
  suite, and the per-flow CSV export has stable columns.
- `AI/agent`: extend the existing agent test harness to drive a
  `workflow`-type `RuntimeConfig` end-to-end through `WorkflowAssistant`
  using fake LLM/search/lookup doubles, asserting it completes without
  raising — the direct regression test for the exact `NotImplementedError`
  this phase removes.
- A live smoke test (a real call, a real published flow, a real fake-PMS
  double) once LiveKit/Plivo infra exists — gated on the pre-existing infra
  TODO item, not a new blocker this phase introduces.

---

## 12. Exit criteria

- All five vertical templates (§7): buildable end-to-end in the portal,
  pass `POST /call-flows/validate`, publish, and complete a scripted
  live-mode run (fake doubles, no live infra needed) without raising
  `NotImplementedError`.
- Each of the five templates declares a distinct intake field set including
  at least one `select` and one `multiselect` field, and the scripted run
  ends with a `call_captures` row whose `data` validates against the pinned
  flow version's definitions — the "work intake form" loop closed
  end-to-end: authored in the portal, filled by voice, stored versioned,
  visible on call detail, exportable as CSV.
- `packages/flow-engine`, `Backend/api`, and `AI/agent` test suites green,
  each extended with this phase's new coverage, not just unchanged.
- Zero behavior change to existing `prompt`-type flows — `Assistant` and its
  code path are untouched; only `workflow`-type flows gain new behavior.
- Every new synchronous node (Knowledge, Lookup, live Action dispatch) has a
  timeout, a required error path, and a trace span — no exceptions.
- Re-stating §1's non-goals here on purpose: this phase does not fix LLM
  latency, does not stand up live telephony infra, does not add self-service
  tenant onboarding, and does not add open-ended repeating line-item capture
  (bounded choice fields per §6 are in; a restaurant order cart is not).
  Those remain open items in `TODO.md`, unaffected by this phase's
  completion.

---

> **Status — 2026-07-05. Implemented and verified live**, not just written —
> every capability below was exercised for real (pytest against live
> Postgres/Redis, a live Playwright browser session against the real
> backend, real generated `.ics` files parsed back, a real mocked-HTTP
> connector call), the same rigor every earlier phase's status note holds
> itself to.
>
> **The core unlock (§2) is real**: `AI/agent/src/agent.py`'s
> `_flow_system_prompt`/`_flow_greeting` `NotImplementedError` branches are
> gone — deleted, not just unreachable — because `WorkflowAssistant` now
> exists and actually drives `packages/flow-engine`'s `Engine` through
> `Agent.llm_node`'s own documented override seam (not a raw
> `session.on("user_input_transcribed")` hook, which would have bypassed the
> SDK's turn-taking/interruption/history machinery). Verified with a fully
> offline `AgentSession()` + `session.run(user_input=...)` test — the SDK's
> real pipeline, driven with text instead of audio, no LiveKit room needed —
> proving `llm_node` really is being called, not just present.
> `preemptive_generation` is explicitly disabled per-agent for
> `WorkflowAssistant` only (`turn_handling={"preemptive_generation":
> {"enabled": False}}`): `Engine.step()` mutates `EngineState` on every call
> (unlike a real LLM completion, which is stateless), so speculative
> re-invocation on an interim transcript could silently corrupt turn state —
> caught during implementation, not left as a latent bug.
>
> **Knowledge (§3) and Lookup (§4) nodes are real, live and in the
> simulator alike** — both wired into `Backend/api/app/routers/call_flows.py`'s
> simulator (not just the agent), so a tenant's text-simulator preview and a
> live call see identical grounding/results for the same query, per the
> phase's own stated goal. The Knowledge node's found-vs-not-found TODO
> ("how does a found-vs-not-found answer fold into the current single-exit
> node model") is resolved: it's not a branch — the node always continues to
> `fallback`, either with grounding context folded into the next
> conversation node's system prompt, or without; a `_knowledge_found`
> reserved variable is the escape hatch for a flow author who wants a real
> Decision-node branch instead. **`LookupNode` is a new node kind**
> (`packages/schemas`), backed by a new `api_lookup` connector adapter (GET/
> POST, three auth modes — api_key/bearer/basic — reusing the existing
> encrypted-credentials field) and three new service-token `/internal/*`
> routes. The timeout design is deliberately layered: `_dispatch()`
> (`Backend/api/app/routers/connectors.py`) wraps only the adapter's network
> call in `asyncio.wait_for`, never the surrounding DB writes — a timeout
> always leaves the `ActionRun` in a terminal `"failed"` state, never a
> stuck `"queued"` row, and never risks corrupting the session's transaction
> the way wrapping the whole dispatch would have.
>
> **Action nodes (§5) dispatch for real, live** — fire-and-forget, via a new
> `ActionDispatcher` engine seam (added during implementation; the original
> plan didn't call it out as its own seam alongside `KnowledgeSearcher`/
> `LookupExecutor`, but the same "optional seam, stub when absent" pattern
> made it a natural fit). `ActionRun.trigger="in_call"` — documented as a
> valid value since Phase 3.4, genuinely never written until now — is real.
> **Calendar invites** are real `.ics` files (`icalendar` library) attached
> to the existing `email_smtp` connector's send, parsed-back-and-asserted in
> tests, not just "didn't crash."
>
> **Structured capture (§6) closes the full loop**: `FlowVariable` gained
> `label`/`options` and the `select`/`multiselect` types (additive, every
> pre-Phase-7 flow parses unchanged); typed extraction is validated in code
> (an off-list `select` value is discarded, the engine's existing
> collect-loop naturally re-asks — no new control flow). A new
> `call_captures` table (RLS, in the cross-tenant isolation suite) stores one
> submission per call, pinned to the exact `call_flows.id` version via a
> real FK — resolved by adding `call_flow_id` (and, for template rendering,
> `tenant_name`) to `RuntimeConfig` itself, a gap the plan hadn't
> anticipated: the agent only ever sees the resolved config, never queries
> Postgres directly, so both had to travel in the contract. Backend/api
> re-validates captured values against the pinned version's own definitions
> before insert (the agent is a service, not the source of truth) — an
> unknown field or off-list value is a 422, not a silent write. Portal:
> call-detail "Captured details" card (renders against the pinned
> version's labels, not the flow's possibly-since-edited current ones),
> per-flow-version captures CSV export (deliberately not per-lineage — see
> the code comment on why aggregating across versions would reintroduce the
> exact column-instability problem the design avoids).
>
> **Five vertical templates (§7), live in the template gallery**: chess/
> sports academy, salon & spa, restaurant (reservations, not order-taking),
> resort/boutique hotel, clinic (non-emergency booking only — the persona
> prompt itself instructs the agent to redirect anything urgent to emergency
> services, since this flow deliberately doesn't attempt triage). Each
> exercises the same primitives — typed intake → Lookup → Decision →
> Knowledge → calendar-invite Action → End — proving one engine generalizes
> across industries rather than five bespoke builds. Verified live: created
> an `api_lookup` connector through the real Settings UI, picked the chess-
> academy template, opened its Lookup node and confirmed the connector
> picker/request-field/response-mapping/timeout UI all render against real
> template data, opened the Variables tab and confirmed the typed editor
> (label + type picker, including the two new choice types) renders
> correctly — a real Playwright session against the real backend, zero
> console errors.
>
> **151 new/changed backend-adjacent tests across four packages, all
> green**: `packages/schemas` 10 (up from 6), `packages/flow-engine` 47 (up
> from 25), `Backend/api` 303 (up from 274, including the full ~34-minute
> RLS-isolation-suite run), `AI/agent` 4 new offline `WorkflowAssistant`
> tests (the pre-existing live-Sarvam eval suite's own documented flaky test
> was re-confirmed flaky in isolation, not a regression this phase
> introduced). Portal: `npm run build` clean, then browser-verified live
> against the real backend, not just typechecked.
>
> **Deviations / honest gaps, in the same spirit as every prior phase's
> status note:**
> - **Still gated on the pre-existing infra gap, unchanged by this phase**:
>   no self-hosted LiveKit server or Plivo account exists in this
>   environment, so `WorkflowAssistant` has never carried an actual live
>   voice call — verified as far as this environment allows (a real
>   `AgentSession`, the SDK's real `llm_node` pipeline, real STT-equivalent
>   text input), not further. This is the same boundary every telephony-
>   adjacent claim in this repo has carried since Phase 4.
> - **The underlying LLM time-to-first-token issue (HANDOVER.md §4) is
>   untouched** — still 4–13s vs. a <1.5s budget. This phase's own §10
>   flagged that adding synchronous nodes raises the stakes on that decision
>   rather than resolving it; that remains true and unresolved.
> - **No proactive hang-up after an `EndNode`** — `WorkflowAssistant` speaks
>   the closing line and then waits for the human to end the call, exactly
>   matching the existing prompt-type flow's behavior (which has no concept
>   of "done" at all). Not a regression, just not a new capability either.
> - **No `call_flows` delete/rename/duplicate routes still** (a pre-existing
>   gap, Phase 3.2's own deferred item) — the two throwaway "Chess / sports
>   academy" draft flows created during this phase's own browser
>   verification could not be cleaned up via the API and were left in the
>   seeded demo tenant's Flow Studio list; harmless (draft, unpublished,
>   clearly named) but worth knowing if you're looking at that tenant's
>   flow list and wondering where they came from.
> - **A post-call LLM extraction pass over the transcript** (the
>   Vapi/Retell-style backfill for values a caller stated but in-call
>   extraction missed) is deliberately not built — as the plan called out,
>   less urgent than it sounds, since the call-end report already persists
>   whatever `EngineState.variables` holds however the call actually ended.
> - **Cross-call contact dedupe / CRM sync** is out of scope by design — a
>   capture row is per-call; pushing into a tenant's own CRM is what the
>   webhook connector is for.
> - **`calendar_api` connector type (live Google/Microsoft Calendar push)**
>   not built — exactly as scoped in §1, `.ics`-over-email is the real
>   default; OAuth-based live push is a fast-follow gated on a tenant
>   completing a consent flow, a product/legal seam like Razorpay in Phase
>   5, not an engineering one.

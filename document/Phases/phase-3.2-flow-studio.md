# Phase 3.2 — Flow Studio (visual, step-based call flows)

**Owner:** Frontend engineer + backend/agent engineer (this is a joint phase)
**Duration:** 3–4 weeks (the biggest 3.x sub-phase — it's the product's core surface)
**Depends on:** Phase 3.1 (component kit); Sarvam LLM access (already have)
**Does NOT depend on:** LiveKit — the text simulator makes flows fully testable
without voice.

---

## 1. Objective

Replace the single-textarea "flow editor" with a **visual, node-based Flow Studio**:
tenants design conversations as explicit steps on a canvas — greet, collect
information into variables, branch on conditions or intent, look up knowledge, fire
actions, hand off, end — and test them in a text chat before publishing. This is the
feature that turns Intelzo from "a prompt with a voice" into a workflow product, and
it is the standard interaction model across the industry (Retell Conversation Flow,
Vapi Workflows, Bland Pathways, Synthflow, Voiceflow canvases).

Two extension points are deliberately built here and filled later: the **Knowledge
node** (activated by 3.3) and the **Action node** (generic webhook works immediately;
email/SMS/WhatsApp activate with 3.4).

## 2. Flow model — `flow_json` v2

`FlowConfig` in `packages/schemas` becomes a discriminated union on `type`.
`{type:"prompt"}` (today's shape) remains valid forever; the agent's existing path for
it is untouched. New shape:

```jsonc
{
  "type": "workflow",
  "settings": {
    "persona_prompt": "You are Riya, the receptionist at …",   // global system prompt
    "max_duration_seconds": 600,
    "success_criteria": "An appointment was booked …"          // consumed by 3.5
  },
  "variables": [
    {"name": "customer_name", "type": "string",  "description": "Caller's full name", "required": true},
    {"name": "party_size",    "type": "number",  "description": "Number of guests"},
    {"name": "is_existing",   "type": "boolean", "description": "Existing customer?"}
  ],
  "nodes": [
    {"id": "start",   "kind": "start",        "greeting": "Hi, thanks for calling {{tenant_name}}!"},
    {"id": "collect", "kind": "conversation", "objective": "Find out what the caller needs and collect customer_name.", "collect": ["customer_name"]},
    {"id": "route",   "kind": "decision",     "branches": [
        {"when": {"intent": "book_table"},              "to": "booking"},
        {"when": {"var": "is_existing", "eq": true},    "to": "existing"},
        {"when": "default",                             "to": "faq"}]},
    {"id": "faq",     "kind": "knowledge",    "collections": [], "fallback": "escalate"},   // 3.3
    {"id": "notify",  "kind": "action",       "action": {"connector": "webhook", "...": "…"}}, // 3.4
    {"id": "handoff", "kind": "transfer",     "number": "+91…"},                             // live in Phase 4
    {"id": "end",     "kind": "end",          "closing": "Thanks {{customer_name}}, goodbye!", "outcome_tag": "completed"}
  ],
  "edges": [{"from": "start", "to": "collect"}, …]
}
```

**Node kinds v1:** `start`, `conversation` (LLM-driven state with an objective and
optional variables to collect), `decision` (rule conditions on variables + LLM intent
routing), `knowledge` (3.3 stub), `action` (webhook now, connectors in 3.4, with
response→variable mapping), `transfer` (disabled until Phase 4), `end`.

**Variables are the "dynamic" layer:** collected in `conversation` nodes via LLM
extraction, readable everywhere through `{{variable}}` templating (node prompts,
closing messages, and — in 3.4 — action payloads and email bodies), persisted into
`calls.outcome` at call end so they show on the call detail page.

## 3. Execution engine — `packages/flow-engine` (new Python package)

One engine, two consumers, so the simulator and real calls can never diverge:

- **AI/agent** (voice): wraps the engine in the LiveKit session. The engine composes
  the LLM context per node (persona + node objective + collected variables + allowed
  transitions) and exposes function tools to the LLM: `set_variable`,
  `goto_node` (constrained to the current node's outgoing edges), `end_call`.
  Rule-based `decision` branches are evaluated in code, not by the LLM; LLM intent
  routing is only used where rules don't decide. This "LLM inside guardrails" split
  is what keeps step flows reliable versus one mega-prompt.
- **Backend/api** (text): new `POST /call-flows/{id}/simulate` — session held in
  Redis (TTL 30 min), request = user message, response = agent reply + current node +
  variable state + transition trace. Requires adding `sarvam_api_key` to
  `Backend/api/app/settings.py` (blank default, 501 when unset — same gating pattern
  as LiveKit/object-storage).

Engine also does **static validation** (used by the editor and as a publish gate):
unreachable nodes, dead-end non-`end` nodes, edges to missing nodes, `{{vars}}`
referenced but never declared/collected, empty objectives.

## 4. Flow Studio UI

Canvas on **React Flow (`@xyflow/react`, MIT)**:

- Node palette (drag to add), custom node cards with kind icon, title, one-line
  summary, and status ring (valid/warning); edges with labels for branch conditions.
- Click node → **config side panel** (right sheet): kind-specific form (3.1's form
  kit), variable pickers with autocomplete on `{{`.
- Auto-layout button (dagre), minimap, zoom/fit controls, multi-select drag,
  undo/redo (in-memory), **autosave** drafts (debounced PATCH, "Saved ✓" indicator).
- **Validation rail:** live issue list (from the engine's validator via a
  `POST /call-flows/validate` endpoint); publish button disabled while errors exist.
- **Simulator drawer:** "Test in text" opens a chat panel against `/simulate`;
  the canvas live-highlights the current node and shows variable state as it fills.
  This is the demo moment — flows are provably testable with zero voice infra.
- **Template gallery** on New Flow: Receptionist, Lead Qualification, Appointment
  Booking, Support Triage + FAQ, Order Status — each a complete working workflow
  seeded with sensible Indian-market defaults (and one `type:"prompt"` "Simple
  prompt agent" option for tenants who want the old behavior).
- `/flows` list page rebuilt: cards with a mini canvas thumbnail (static SVG render
  of the graph), status/version, assigned endpoints, last edited, kebab menu.

## 5. Versioning & publish semantics (resolves the standing TODO product decision)

Decision: **multiple concurrently published flows per tenant are allowed; publishing
is per flow lineage.**

- Migration: add `call_flows.flow_group_id UUID NOT NULL` (backfilled = own id for
  existing rows). "Create new version" keeps the group id; version increments within
  the group.
- `POST /call-flows/{id}/publish` now archives only other published rows **in the
  same group**, then **repoints** any `telephony_endpoints.call_flow_id` referencing
  older versions of the group to the new row (in one transaction) and invalidates
  their runtime-config cache. Endpoints therefore always ride the published head of
  the lineage they were assigned — publishing v3 updates live traffic, as tenants
  expect.
- The publish dialog shows: validation result, which version is being replaced, and
  which endpoints will switch.

## 6. Technical tasks (build order)

1. `packages/flow-engine`: schema (pydantic, discriminated union), validator, executor
   with pluggable LLM client; unit tests with a **scripted fake LLM** (no network) for
   deterministic transition/extraction tests.
2. Backend: `flow_group_id` migration + publish/repoint change; `/validate` +
   `/simulate` endpoints; `sarvam_api_key` setting; pytest coverage incl. simulate-501.
3. Agent: workflow branch in the session builder consuming the engine;
   `type:"prompt"` path untouched; collected variables → `POST` into `calls.outcome`.
4. Portal: canvas, node panels, validation rail, autosave, simulator drawer,
   templates, list page, publish dialog.
5. Seed: demo tenant gets one workflow-type flow (Appointment Booking template) next
   to its existing prompt-type flow.

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| Engine unit suite (fake LLM) | rule branches, LLM-routed branches, variable extraction, guarded `goto_node`, validator catches every §3 error class |
| Simulate happy path via API | scripted conversation reaches `end`, variables filled, trace correct |
| Prompt-type regression | existing flows/simulator/agent behavior byte-identical for `type:"prompt"` |
| Publish semantics | two lineages published simultaneously; publishing v2 repoints only its own group's endpoints; cache invalidated |
| Studio e2e (Playwright) | build a 5-node flow from blank canvas → validate → simulate in drawer → publish, zero console errors |
| Cross-tenant | flow/simulate endpoints 404 across tenants (RLS suite extension) |

## 8. Rollout & exit criteria

Exit: a non-engineer builds "restaurant booking with FAQ fallback" from the template
gallery, customizes two nodes, proves it in the text simulator, and publishes — in
under 15 minutes, without documentation. Voice execution of workflow flows is
verified as far as the engine unit/simulator level this phase; live-voice
verification happens when self-hosted LiveKit lands (TODO.md infra item).

> **Status — 2026-07-04.** Implemented and verified live. `packages/flow-engine`
> (new package) ships `validate_workflow()` (14 structural checks: missing/duplicate
> start, missing end, dangling edges, unreachable nodes, dead ends, decision-default
> requirements, undeclared template variables, empty objectives, wrong outgoing-edge
> counts) and `Engine` (turn-based executor: rule branches evaluated in code, LLM
> consulted only for conversation replies/variable extraction and intent
> classification — "LLM inside guardrails" per §3) with a `FakeLLM` test harness — 25
> unit tests, zero network calls. The workflow schema itself (node/edge/variable
> types) lives in `packages/schemas` rather than `packages/flow-engine` — a
> deliberate deviation from this doc's exact wording (see below).
>
> **Backend:** `call_flows.flow_group_id` migration (version-lineage id, backfilled
> by `(tenant_id, name)` grouping since Postgres can't `server_default` off a sibling
> column); `publish` now archives + repoints only within one lineage instead of
> tenant-wide, resolving the standing "can a tenant have >1 published flow" TODO —
> yes, different lineages publish independently. `POST /call-flows/validate`
> (live editor feedback) and `POST /call-flows/{id}/simulate` (Redis-backed session,
> 30 min TTL, standalone Sarvam HTTP client in `app/sarvam_llm.py`) both shipped; 22
> new/rewritten backend tests, 116/116 green. `Backend/api/scripts/seed.py` gained a
> second demo flow ("Appointment Booking", workflow-type, draft) alongside the
> existing prompt-type "default".
>
> **Portal:** full Flow Studio at `/flows/[id]` for workflow-type flows — `@xyflow/react`
> canvas with 7 node-kind cards, drag-to-reposition, click-to-select, a side-panel
> editor per node kind, a live validation rail (debounced `/call-flows/validate`
> calls), autosave drafts, a text-chat simulator drawer that highlights the current
> node on canvas, a flow-settings/variables dialog, and a 3-option template gallery
> (Simple prompt agent / Appointment Booking / Blank workflow) on "New flow".
> Prompt-type flows keep their original single-page form untouched.
>
> **Three real bugs found and fixed during this session's own review/verification**
> (not user reports): (1) the engine's `_advance()` only returned the *last*
> auto-advanced node's message, silently swallowing a transfer node's "I'll transfer
> you…" announcement when it was immediately followed by an end node — caught by a
> unit test, fixed by accumulating all spoken segments; (2) `settings.persona_prompt`
> was never actually template-rendered before being sent to the LLM (`{{tenant_name}}`
> would have appeared literally in every system prompt) — caught during test design
> before shipping, fixed and locked in with a regression test in both the engine and
> validator; (3) the command-palette-style bug class repeated itself here in a
> different form during backend testing: the RLS isolation test suite's raw-SQL
> tenant fixture didn't include the new required `flow_group_id` column, breaking 20
> unrelated tests — fixed by updating the fixture, not by loosening the column's
> `NOT NULL` constraint.
>
> **Deviations from this doc, flagged rather than silent:**
> - **Schema lives in `packages/schemas`, not `packages/flow-engine`.** `RuntimeConfig.flow`
>   needs one contract every consumer (Backend/api, AI/agent, AI/providers) can parse
>   without a new dependency edge; `packages/flow-engine` imports those types from
>   `intelzo_schemas` and adds only the validator + executor (behavior, not shapes).
> - **Canvas edges are read-only/computed, not hand-drawn.** Repointing "what comes
>   next" (a start/conversation node's single edge, a decision branch's target, a
>   knowledge fallback, an action/transfer target) happens via a dropdown in the node
>   side-panel, not by dragging a connection on the canvas. Building per-node-kind
>   handle validation for free-form edge-drawing was cut to ship a working builder
>   across all four 3.x sub-phases this session — the canvas still *visualizes* every
>   connection (including branch labels), it just isn't the editing surface for them.
> - **No minimap, no multi-select drag, no undo/redo, no dagre auto-layout** — a
>   simple BFS-leveled layout runs once for nodes that have never been positioned
>   (fresh templates/new flows); manual dragging is preserved via autosave afterward.
> - **Live voice execution of workflow flows is explicitly not implemented.**
>   `AI/agent/src/agent.py` gained a defensive branch (`_flow_system_prompt`/
>   `_flow_greeting`) that raises a clear `NotImplementedError` instead of an
>   `AttributeError` if a workflow-type flow is ever assigned to a live endpoint —
>   fails loudly and specifically, not silently or confusingly.
> - **`Backend/api`'s `sarvam_api_key` setting is blank by default**, same gating
>   pattern as `livekit_*`/`object_storage_*` — never copied from `AI/agent/.env.local`
>   (treat each service's credential as independently rotatable, per this session's
>   security posture). `/call-flows/{id}/simulate` is fully implemented and
>   pytest-verified with a monkeypatched LLM; live network verification against the
>   real Sarvam API needs the user to set their own key in `Backend/api/.env.local` —
>   the browser pass this session confirmed the clean 501 "not configured" path
>   instead, the same acceptable end-state Phase 3's `/test-agent` established for
>   LiveKit.
> - **Knowledge/action node kinds are structurally complete stubs**, exactly as
>   planned — they always take their fallback/`to` target and log a trace note;
>   Phase 3.3/3.4 activate them for real.

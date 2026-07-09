# Phase 3.4 — Connectors & Actions (the agent can *do* things)

**Owner:** Backend engineer + frontend engineer
**Duration:** 2–3 weeks
**Depends on:** Phase 3.2 (Action node + variables), 3.3's `arq` worker (or build the
worker here if 3.4 runs first — the two sub-phases are order-independent)
**Relation to Phase 4:** no telephony required — email/SMS/WhatsApp sends are plain
HTTPS/SMTP from the backend, independent of how the call itself arrives.

---

## 1. Objective

Let the agent trigger real-world side effects **during** a call ("I've emailed you
the brochure") and **after** it ("owner gets a WhatsApp summary of every missed
booking") through a **connector framework**: tenants configure credentialed
integrations once in Settings, then use them as Action nodes in Flow Studio and as
post-call automation rules. Launch set: **Email, SMS, WhatsApp, generic
Webhook/HTTP** — the webhook is the universal adapter that covers JIRA, Zoho, food
platforms (e.g. the "Zomato-like" partner-API case), internal systems, and anything
else until a native connector exists. Every platform in this market ships this layer
(Vapi/Retell tools, Synthflow actions, Voiceflow integrations); it is what converts
a conversation into business value.

**Self-host constraint, stated precisely:** the *platform* gains no external
dependency — SMTP speaks to whatever mail server the tenant points it at (their own
Postfix, corporate mail, anything). WhatsApp and SMS are, by nature, external
networks: **the tenant brings their own credentials** (Meta WhatsApp Cloud API token;
an SMS aggregator account — MSG91 / Exotel / Twilio adapters, since Indian SMS
legally requires a DLT-registered sender). Blank-by-default, clean errors when
unconfigured — the established `501` gating pattern.

## 2. Connector framework

```
connectors  (id, tenant_id, type email_smtp|sms|whatsapp|webhook, name,
             config JSONB, credentials_encrypted BYTEA, status active|disabled,
             last_test_at, last_test_ok, created_at, updated_at)
action_runs (id, tenant_id, call_id NULL, connector_id, trigger in_call|automation|test,
             node_id NULL, status queued|sent|failed|retrying, request_summary JSONB,
             response_summary JSONB, error, attempts, created_at, finished_at)
```

- **Credentials encrypted at rest** with Fernet (`cryptography`, already-permissive
  license); key from new `settings.credentials_encryption_key` (blank default →
  connector creation returns 501 until set; key generation documented). Credentials
  are write-only through the API — never echoed back, UI shows `••• last-4`.
- Every connector card has **"Send test"** (test email to self, test webhook ping
  with signed sample payload…) writing an `action_runs` row — the debugging story
  from day one.
- Connector types and their `config`:
  - **`email_smtp`** — host, port, TLS mode, username, from-address/name.
    Multiple email connectors per tenant allowed (e.g. `bookings@`, `support@`) —
    this plus multiple Action nodes is the "multiple emails in a single flow" ask.
  - **`sms`** — provider `msg91|exotel|twilio` + provider-shaped params (adapter
    interface; one class per provider, ~50 lines each). DLT template ID field for
    Indian providers.
  - **`whatsapp`** — Meta Cloud API: WABA phone-number-id + access token.
    Supports **session messages** (free-form, valid within Meta's 24h
    customer-service window — always fine for "message the caller who just called")
    and **template messages** (pre-approved, for out-of-window sends like alerts to
    the owner). BSP adapters (Gupshup/MSG91) are catalog entries later.
  - **`webhook`** — URL, method, static headers, optional secret → payloads signed
    `X-Intelzo-Signature: sha256=…` (HMAC), retries with backoff, 10s timeout.
    This is how a tenant reaches JIRA/Zoho/Sheets/their own backend today.

## 3. Actions in flows (activates 3.2's Action node)

Action node config = pick connector → fill a type-shaped form:

- **Templating everywhere** with the flow's variables plus built-ins:
  `{{customer_name}}`, `{{caller_number}}`, `{{call_summary}}` (3.5),
  `{{transcript_url}}`, `{{tenant_name}}`, `{{now}}`. Strict `{{var}}` substitution —
  no expression language, no code execution (deliberate: safe, predictable,
  debuggable).
- Email: to (variable-capable, e.g. an address collected during the call), cc,
  subject, body (rich-text-lite). SMS/WhatsApp: recipient + body/template + params.
  Webhook: JSON body template + **response mapping** (`$.data.ticket_id →
  {{ticket_id}}`) so a created JIRA ticket number can be spoken back to the caller.
- **Execution is async-by-default**: the engine enqueues to `arq` and continues
  speaking ("I'm sending that now") — a slow SMTP server must never stall a live
  call. `wait_for_result: true` opt-in (webhook only, for response mapping) with a
  hard 5s budget and a timeout edge.
- N action nodes per flow, naturally — confirmation email to the caller *and* a
  notification to the owner *and* a CRM webhook in one flow.

## 4. Post-call automations

Settings → Automations: rule list per tenant —
`WHEN call ends [AND status/outcome_tag/flow matches] THEN run actions [with templating]`.
Stored as `automations` table (tenant_id, name, trigger_filter JSONB, actions JSONB,
enabled). Evaluated by the worker on the call-ended event. Covers the two
highest-value cases immediately: "email me every failed call" and "WhatsApp the
caller a summary/booking confirmation after every completed booking flow."

## 5. Portal surfaces

- **Settings → Connectors:** card grid (type logo, name, status dot, last-test
  result), guided create dialogs per type (SMTP with common-provider presets;
  WhatsApp with a "where to find these values" help panel), Send-test button.
- **Settings → Automations:** rule builder (condition selects + action list).
- **Flow Studio:** Action node panel (connector picker + templated form + variable
  autocomplete), simulator executes actions in **dry-run** (renders the exact
  payload/email into the trace instead of sending — visible, not silent).
- **Call detail → "Actions" tab:** every `action_runs` row for the call with status,
  latency, rendered payload summary, retry button on failures.
- **Activity page (Analyze section):** global action-run log, filterable.

## 6. Technical tasks

1. Migrations: `connectors`, `action_runs`, `automations` (+RLS); Fernet key setting.
2. Adapter layer: `email_smtp` (aiosmtplib, MIT), `sms` 3 providers, `whatsapp`
   Cloud API client (httpx), `webhook` with HMAC+retry — one interface
   (`send(action, context) -> RunResult`), unit-tested against mocked transports.
3. Worker jobs: action execution with backoff (3 attempts), automation evaluator,
   dead-letter status + UI surfacing.
4. Routers: connectors CRUD (+test), automations CRUD, action-runs list; pytest incl.
   credential write-only round-trip, cross-tenant RLS, 501-unconfigured, HMAC
   signature correctness.
5. Flow-engine: action-node execution (enqueue/dry-run/wait_for_result), response
   mapping, timeout edge.
6. Portal: the four surfaces in §5.
7. Seed: demo tenant gets a webhook connector pointed at a local echo endpoint so
   the simulator's dry-run and the Actions tab demo without any real credentials.

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| Adapter unit suite (mocked transports) | correct wire payloads for all 4 types incl. WhatsApp template vs session paths |
| End-to-end vs real SMTP (MailHog container, self-hosted) | flow with 2 email actions + 1 webhook → 3 `action_runs` sent, correct rendered templating |
| Webhook consumer | HMAC verifies; retry/backoff on 500s; dead-letter after 3 |
| In-call latency | async action enqueue adds < 20 ms to engine step; `wait_for_result` respects 5s cap and takes timeout edge |
| Simulator dry-run | payloads rendered in trace, nothing actually sent |
| Security | credentials never in API responses/logs; cross-tenant RLS on all 3 tables |

## 8. Exit criteria & later catalog

Exit: restaurant demo flow collects an email mid-conversation, sends the caller a
confirmation email + the owner a WhatsApp (or dry-run where creds absent), creates a
webhook ticket whose ID the agent speaks back, and every step is visible in the
Actions tab. **Native catalog built on this framework as demand dictates (each ~2–4
days):** JIRA, Zoho CRM/Desk, Google Sheets, Slack, Cal.com booking, Shopify,
Freshdesk — explicitly out of 3.4 scope.

> **Status — 2026-07-04.** Implemented and verified live, with the connector
> framework's core (encryption, adapters, run log, post-call automations) real and
> working end-to-end — verified with an actual outbound HTTP call to a public echo
> endpoint (httpbin.org), not just mocks. `connectors`/`action_runs`/`automations`
> tables with RLS; Fernet-encrypted credentials (`credentials_encryption_key`,
> blank-gated 501 exactly like every other secret in this codebase); adapters for
> **webhook** (HMAC-signed, real) and **email_smtp** (real `aiosmtplib` send, works
> against any self-hosted SMTP server) fully implemented; **SMS** only implements
> Twilio's stable, well-documented REST API for real — MSG91/Exotel return a clear
> "not implemented" `ActionRun` failure rather than silently sending a malformed
> request against an unverified wire format; **WhatsApp** implements Meta Cloud API
> session messages (template messages, needed for out-of-window sends, aren't
> built). `POST /connectors/{id}/test` writes a real `ActionRun`.
>
> **The single most important integration point: automations fire for real on call
> completion.** `PATCH /internal/calls/{id}` (the agent's own existing call-end
> report, unchanged from Phase 2) now evaluates the tenant's enabled automations and
> dispatches matching ones through the real adapter — "email me every failed call" is
> not a demo, it is wired into the actual call lifecycle. 34 new backend tests
> (adapters + connectors CRUD + the automation-fires-on-completion integration test
> itself), 177/177 total green. Portal: Settings → Connectors (card grid, guided
> per-type create dialogs, send-test with live status), Settings → Automations
> (status-trigger + connector + templated-message rule builder), the Flow Studio
> Action node now picks a real connector, and the call detail page shows every
> `ActionRun` for that call.
>
> **Deviations from this doc:**
> - **No `arq` worker** — action dispatch runs inline (within the automation-firing
>   request, or the simulator's dry-run, or a manual test), not enqueued. Matches
>   the same "no background worker infra without a concrete need" call made in 3.3;
>   Phase 3.4's own dependency line let 3.3 or 3.4 build it, neither needed to.
> - **`Backend/api`'s flow-engine action-node execution is dry-run only, and
>   connector-agnostic** — the engine (used by the simulator) renders whatever
>   string values live in a node's opaque `action` dict through the same
>   `render_template` used elsewhere and logs the result to the trace; it does not
>   import or know about `Connector`/`ActionRun` at all (those are Backend/api-only
>   concepts, kept out of the standalone `packages/flow-engine` on purpose — see
>   Phase 3.2's schema-boundary rationale). **Live in-call dispatch of an action
>   node during a real voice call is not built** — same "portal + backend done, live
>   voice integration deferred" boundary as every other phase this session.
> - **One action per automation**, not the doc's implied action list — kept the
>   rule builder to one connector + one templated message for this pass; multiple
>   actions per automation is additive (a list instead of a single template) whenever
>   a real tenant asks for it.
> - **No dead-letter/retry-with-backoff** — a failed dispatch is recorded as
>   `status="failed"` with the real error and left there; the portal's Send Test
>   button doubles as the retry mechanism (create/edit the connector, test again).
>   Automations don't currently expose a "retry this specific failed run" action.
> - **`wait_for_result`/response-mapping into flow variables** (the doc's "a created
>   JIRA ticket number can be spoken back to the caller") isn't built — the
>   simulator's dry-run has no live network step to map a response from yet.

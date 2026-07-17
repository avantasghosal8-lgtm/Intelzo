# Intelzo — Deferred / Pending Tasks

Running list of work explicitly set aside during development so it doesn't get lost
between sessions (`TodoWrite` in-session todos don't persist). Append new items here as
they come up. Move items to **Done** with a date instead of deleting them.

## Pending

- [ ] **Post-call notifications: activate the two delivery channels** — the
      "after every call, email + SMS the academy with all details" feature is
      built and verified firing end-to-end (automations `Post-call report —
      email/SMS` on the demo tenant; templates carry caller/time/duration/
      outcome/sentiment/summary + captured booking fields; every attempt is
      recorded as an ActionRun on the call). Both channels are blocked on
      user-side account steps: (1) **email** — connector "Academy email
      notifications" (smtp.gmail.com as webdzotech@gmail.com) has a
      placeholder password; needs a Gmail App Password (Google Account →
      Security → 2-Step Verification → App passwords), then update the
      connector's credentials in portal Settings → Connectors; (2) **SMS** —
      Plivo returned "Geo-permission to the destination country is not
      enabled"; enable India messaging in Plivo Console → Messaging → Geo
      Permissions, and note India SMS formally needs DLT registration
      (multi-week, already tracked under Telephony below) — WhatsApp via
      Meta Business API is the better India "message" channel once a Meta
      account exists. Added 2026-07-16.

- [ ] **Post-call notifications: empty capture fields render as raw
      `{{child_name}}`-style placeholders** — on calls that end before any
      booking detail was collected, the notification templates show the
      un-rendered `{{...}}` tokens instead of a "—"; `render_template`
      leaves unknown variables as-is by design. Cosmetic; fix would be
      defaulting a flow's declared-but-uncaptured variables to a dash when
      building automation variables in
      `internal.py::_run_automations_for_call`. Added 2026-07-16.

- [ ] **Phase 8: SQL Server / Oracle / MongoDB database connector providers** —
      only Postgres (asyncpg) and MySQL (aiomysql, live-verified against a real
      MySQL 8 container this session) shipped; `db_connector_adapters._PROVIDER_HANDLERS`
      is the open seam for the rest, per the phase doc's own build order. Added
      2026-07-05.

- [ ] **Phase 8: API-connector operations editor has no per-operation headers row
      UI** — `config.operations[].headers` and `config.default_headers` are fully
      supported server-side (`ApiLookupAdapter`), but the portal's operations
      editor (`connector-editor-sheet.tsx`) only exposes method/URL/query/body —
      a tenant needing a custom header today has to know to add it via the
      connector's raw config some other way. Added 2026-07-05.

- [ ] **Phase 8: test-console "click response field to map it" micro-interaction
      not built** — the test console shows the real response JSON and a Lookup
      node's response-mapping is fully functional (including nested dot/bracket
      paths), but copying a field name from the response into the mapping is
      still manual typing, not a click. Added 2026-07-05.

- [ ] **Phase 8: DNS-rebinding protection for the egress/SSRF guard** —
      `app/egress_guard.py` resolves and checks a host once, ahead of the actual
      httpx/DB-driver connection; a DNS-rebinding attacker could change what the
      hostname resolves to in between. Documented as a known limitation in the
      module's own docstring; full protection needs pinning the resolved IP into
      the actual connection (a custom httpx transport, equivalent for each DB
      driver). Added 2026-07-05.

- [ ] **Phase 8: database connectors use a fresh connection per call, no pool** —
      a deliberate v1 simplification (same "no background worker" pattern this
      project already applies elsewhere), fine at current scale; a persistent,
      per-connector-capped pool would reduce connect latency on hot paths. Added
      2026-07-05.

- [ ] **Phase 8: Forms page has no "used by N flows" count** — scoped out of the
      Forms list view (name/field-count/captures-count only) since forms are
      copied into a flow's own `variables` at attach time, not referenced live —
      tracing which flows currently contain a given form's fields would need a
      content scan across every flow, not a stored reference. Added 2026-07-05.

Genuine blockers only from here down — each one needs a live account/credential this
environment doesn't have, a legal/business decision only a human can make, or infra
larger than a single pass (see **Done**'s Phase 7 entry for a burn-down of everything
that turned out *not* to be blocked, resolved 2026-07-05).

- [ ] **Phase 5: real payment gateway (Razorpay)** — `billing.assign_plan()`'s
      `source: Literal["manual", "razorpay_webhook", ...]` parameter is the seam a
      webhook handler plugs into as a second caller, per the original design intent;
      no gateway account/integration exists yet. Added 2026-07-04.

- [ ] **Phase 5: no retry/dead-letter for usage-alert dispatch or Redis counter
      increments** — consistent with this project's standing "no background worker"
      decision carried into Phase 5; a failed alert dispatch is recorded
      (`ActionRun.status="failed"`) but never retried automatically. Added 2026-07-04.

- [ ] **Phase 5: margin report's infra allocation is a manually-updated estimate**
      (`vendor_rates.yaml`'s `total_infra_cost_inr_month`), not measured real spend —
      needs real infra billing data to automate against, which only exists once
      Terraform (Phase 6) is actually applied to a live AWS account. Added 2026-07-04.

- [ ] **Phase 5: `scripts/reconcile_usage.py` takes vendor numbers as CLI args** —
      Sarvam has no programmatic usage-export API to pull real invoice numbers from
      automatically; matches the doc's own "manual this phase" rollout plan. Added
      2026-07-04.

- [ ] **AWS infra: actually run `terraform apply`** — Terraform for EC2 + S3 + RDS
      now exists and validates clean (`infra/terraform/`, Phase 6, 2026-07-05), reworked
      from the original EKS plan per an explicit user decision (plain EC2, not
      Kubernetes). No AWS account/credentials exist in this environment, so nothing has
      been applied — see `infra/terraform/README.md`'s "what's deliberately NOT built"
      section for the full remaining gap list (domain/TLS/ALB/WAF, CloudWatch alarms,
      rolling deploys, custom-metric autoscaling). Self-hosted LiveKit + production
      whisper/indic-tts deployment are separately still deferred, unchanged from
      2026-07-03 — see `document/Phases/phase-1-core-voice-agent.md` §5 "Infra (week 1)".

- [ ] **LLM time-to-first-token latency fix** — `sarvam-30b`/`sarvam-105b` currently
      5–13s TTFT live, ~4x over the p50 < 1.5s budget. Root-caused as far as the client
      side allows: ruled out model size (105b is slower, not faster) and `reasoning_effort`
      (only accepts low/medium/high, doesn't fix it). Needs a business decision on path
      forward: (a) ask Sarvam directly, (b) swap the LLM provider while keeping Sarvam
      STT/TTS, (c) mask via spoken filler + `preemptive_generation` (band-aid, not a fix).
      Full findings: `document/Phases/phase-1-core-voice-agent.md` §6 risk flag.

- [ ] **Legal review: `piper-tts` PyPI package is GPL-3.0-or-later** (confirmed by
      extracting the wheel's METADATA — `License: GPL-3.0-or-later`, from
      `OHF-voice/piper1-gpl`, not the original MIT `rhasspy/piper`). Used in
      `AI/services/indic-tts` as an isolated backend microservice (called over HTTP, not
      linked into our codebase) — the common pattern for keeping GPL copyleft from
      spreading to proprietary calling code, but this is a genuine GPL dependency in the
      stack for a paid product and deserves an explicit legal sign-off before production,
      not just an engineering assumption. Added 2026-07-03.

- [ ] **Usage-event batching + real-time transcript streaming** (phase-2 doc §4/§5) —
      currently usage events are sent individually (not batched every 5s) and
      transcripts are sent as one batch at call end (not streamed incrementally), both
      documented simplifications. The transcript one matters more: a crashed agent
      process currently loses that call's entire transcript. Added 2026-07-03.

- [ ] **50-concurrent-call load test** (phase-2 doc §7) — not run. Added 2026-07-03.

- [ ] **Self-hosted LiveKit + object storage (MinIO or similar)** — needed to make
      `/test-agent`, the embed widget's actual voice connection, and
      `GET /calls/{id}/recording-url` past its `501` live-testable. All the code is
      written and gated cleanly on `Backend/api/app/settings.py`'s
      `livekit_*`/`object_storage_*` settings (blank by default) — this is an infra
      task, not more engineering. Added 2026-07-03 (phase-3 doc's Status note).

- [ ] **No automated test suite for `UI/portal`/`UI/embed`** — this session's
      correctness gate was `npm run build` (typecheck) + a real Playwright-driven
      browser pass (manual script, not committed as a repo test). Worth adding actual
      component/e2e tests (the phase-3 doc §6 acceptance table is a reasonable start:
      cross-tenant isolation via portal routes, embed widget origin allowlist,
      publish-flow-then-call-uses-new-config) before this grows much further.
      Added 2026-07-03.

- [ ] **Embed widget CDN publishing (S3+CloudFront, `embed.intelzo.in`)** — out of
      scope this session per the AWS-infra deferral; `UI/embed` only runs locally via
      `npm run dev` (`:3200`) for now. Added 2026-07-03.

- [ ] **Lighthouse accessibility/bundle-size check on the portal** (phase-3 doc §6:
      "≥ 90 accessibility, < 150 kB gz widget loader") — not run. `public/widget.js`
      is hand-written vanilla JS (a few KB), so the loader budget is almost certainly
      fine, but not measured. Added 2026-07-03.

- [ ] **Formal Lighthouse run on the portal** (phase-3.1 doc §4/§8: "≥ 90
      accessibility") — still not run; needs a Lighthouse CLI/Chrome environment this
      session didn't have access to. `/usage`'s own CSV export was added in the
      Phase 7 TODO burn-down pass (2026-07-05, mirroring `/calls/export.csv`),
      so that half of this item is done. Added 2026-07-04.

- [ ] **Flow Studio (phase-3.2)** — the flows/endpoints kebab-menu actions
      (rename/duplicate) from phase-3.1's original plan were dropped because the
      backend has no delete/rename/duplicate routes for `call_flows` yet, and the
      full visual node-based editor is phase-3.2's scope, not a UX-pass add-on. See
      `document/Phases/phase-3.2-flow-studio.md`. Added 2026-07-04.

- [ ] **Knowledge Base: pgvector/neural embeddings upgrade** — Phase 3.3 shipped
      Postgres full-text search (tsvector/ts_rank) instead of the originally-planned
      pgvector + self-hosted BGE-M3 embeddings — no GPU/model-download infra was
      available this session. FTS is a real, working v1 (exact/keyword-strong,
      weaker on paraphrase-heavy semantic queries); upgrading is additive (new
      column + index, swap the ranking query) whenever GPU infra exists. See
      `document/Phases/phase-3.3-knowledge-base.md`'s status note. Added 2026-07-04.

- [ ] **Knowledge Base: no background ingestion worker, no URL ingestion, no
      original-file storage** — documents process inline in the upload request
      (fine at current scale); only file upload is supported, not URL sources; only
      extracted/chunked text is kept, not the original bytes (no re-process/
      download-original feature). See phase-3.3 doc's status note. Added 2026-07-04.

- [ ] **Connectors: SMS providers beyond Twilio/Plivo, WhatsApp template
      messages, no `arq` worker/retry-with-backoff** — MSG91/Exotel SMS and
      WhatsApp template messages (for out-of-window sends) aren't implemented,
      only Twilio/Plivo SMS and WhatsApp session messages are; dispatch runs
      inline with no queue, no automatic retry, and no "retry this failed run"
      button. (Live in-call action dispatch itself *was* built in Phase 7,
      2026-07-05 — see that phase doc's status note — this item is now only
      about the remaining provider/reliability gaps.) See
      `document/Phases/phase-3.4-connectors-and-actions.md`'s status note.
      Added 2026-07-04.

- [ ] **Call Intelligence: no worker/cap/truncation, no digest email or usage
      trend charts** — `analyze_call` runs inline in the call-end request with no
      per-tenant daily cap and no long-transcript truncation strategy; the doc's
      weekly digest email and `/usage` tag/sentiment trend charts weren't built.
      Dashboard's "Needs attention" list filters a `page_size=50` recent-calls fetch
      client-side rather than using a dedicated backend filter — fine at demo scale,
      not indefinitely. (Transcript-search highlighting *was* built in the
      Phase 7 TODO burn-down pass, 2026-07-05 — not the numbered Phase 7 doc
      of the same date — that part of this item is done.) See
      `document/Phases/phase-3.5-call-intelligence.md`'s status note. Added
      2026-07-04.

- [ ] **Telephony: no live Plivo account, no running LiveKit server, no
      Egress/recording pipeline, no DTMF-to-transfer, no second trunk, no load
      test, no DLT registration** — `AI/services/telephony-gateway` is real code
      (24 passing tests) but has never bridged an actual phone call; DTMF digits
      are received and logged, not wired to flow-engine's `TransferNode` (needs
      live flow execution, already tracked below); recordings would need Plivo's
      own recording + fetch pipeline, not built; Exotel is the named second-trunk
      candidate but not implemented; DLT registration is a legal/business task,
      not engineering. See `document/Phases/phase-4-telephony-and-sip.md`'s status
      note. Added 2026-07-04.

- [ ] **Phase 6: transcript retention not built** — `app/retention.py`'s daily job
      only purges S3 recording objects past `Tenant.recording_retention_days`;
      transcripts (which feed Call Intelligence search, Phase 3.5) are
      deliberately left alone — a product decision on what "retention" should
      mean for searchable data, not an engineering gap. Added 2026-07-05.

- [ ] **Phase 6: no rolling-deploy mechanism for the single app EC2 instance** —
      `infra/terraform/modules/compute`'s app instance runs Backend/api+portal+
      telephony-gateway via a docker-compose rendered into user_data; redeploying
      a new image today means manually terminating the instance (Terraform
      re-creates it) or `terraform taint`. The agent worker ASG replaces itself
      fine; only the single app instance lacks this. Added 2026-07-05.

- [ ] **Phase 6: agent-worker autoscaling is CPU-based, not the doc's real ask**
      — `document/Phases/phase-6-observability-security-and-scale.md` §5 wants
      HPA/ASG scaling on active-jobs-per-worker (a custom metric the agent would
      need to publish itself, e.g. via CloudWatch `PutMetricData` from a LiveKit
      job hook); `infra/terraform/modules/compute`'s
      `aws_autoscaling_policy.agent_cpu` is a CPU-target-tracking first pass
      instead. Added 2026-07-05.

- [ ] **Phase 6: no domain/TLS/ALB/WAF, no CloudWatch alarms/SNS, no AWS
      Budgets/cost-anomaly detection** — `infra/terraform/` provisions EC2+S3+RDS
      only; the app instance is HTTP-only reachable by IP. See
      `infra/terraform/README.md`'s "what's deliberately NOT built this pass"
      section for the full list. Added 2026-07-05.

## Done

- [x] **Phase 8 — Integration Studio & Forms** (2026-07-06) — implemented in full
      from the plan (`document/Phases/phase-8-integration-studio-and-forms.md`),
      per explicit instruction to build it now rather than wait for review.
      **API connectors**: `api_lookup` rewritten for named Postman-style
      operations (method/path/query/body, per-operation retry on 5xx/network
      errors only), OAuth2 client-credentials (Redis-cached token), query-param
      API-key auth, nested dot/bracket-path response mapping
      (`data.rooms[0].price`) resolved in `packages/flow-engine`, and a cURL
      importer — all fully backward compatible (the legacy single-URL shape
      parses as an implicit "default" operation; every Phase 7 test kept passing
      unmodified). **Database connectors** (new `database` connector type):
      Postgres (asyncpg) and MySQL (aiomysql, live-verified against a real MySQL
      8 container this session) with named, bind-parameterized saved queries —
      SQL injection structurally excluded (named binds only, single-statement
      and forbidden-keyword checks, SELECT-only unless the connector has
      `allow_writes` *and* the query is marked `is_write`), a live schema
      browser, and a Postman-style test console
      (`POST /connectors/{id}/test-run`, separate from the pre-existing
      `/test` so that endpoint's contract never changed). **New SSRF guard**
      (`app/egress_guard.py`): link-local/metadata ranges always blocked, no
      override; loopback/RFC1918 blocked by default, overridable via
      `EGRESS_GUARD_ALLOW_PRIVATE_NETWORK` for self-hosted deployments that
      deliberately network-connect to private tenant infra (or, as here, a
      single-box dev environment testing against its own Postgres). **Forms**:
      a new standalone `forms` table/page — a typed field list (the original
      5 `FlowVariable` types plus `date`/`time`/`datetime`/`email`/`phone`, each
      with real validation: `confirm` read-back-and-confirm, `min`/`max`,
      `pattern`, `allow_past`/`allow_future`) built once and attached to any
      flow's conversation node (copies fields into the flow's own `variables`
      at attach time — deliberately not threaded through `RuntimeConfig`, so
      the agent only ever needs to understand `FlowVariable`, never a second
      "form" concept). **Post-call structured extraction**: a prompt-type
      flow can name a Form as `extraction_form_id`; `call_analysis.py` runs a
      second, independent LLM task against the transcript and writes a
      `call_captures` row (`source="post_call"`), closing Phase 7's explicitly
      deferred "post-call LLM extraction backfill" — every value re-validated
      through the same `validate_typed_value` the live in-call collection loop
      uses (hoisted to a module-level function in `packages/flow-engine`
      precisely so both paths share one implementation).
      <br><br>
      **Two real, pre-existing bugs found and fixed during this session's own
      browser verification, not just written and assumed correct**: (1)
      `DELETE /connectors/{id}` 500'd instead of a clean 409 whenever the
      connector had any run history (`action_runs.connector_id` has no
      cascade, by design — an audit trail) — every connector ever test-sent
      even once was previously undeletable via the API; now matches
      `voice_configs.py`'s existing catch-and-409 pattern. (2)
      `call_analysis.py`'s LLM call had no `try/except` around it despite the
      module's own docstring promising fail-silent behavior — a transient
      Sarvam network failure would have 500'd the entire call-completion
      request; both the pre-existing summary/sentiment task and the new
      extraction task now share one guarded `_complete_with_repair` helper.
      <br><br>
      **Verified, not just written**: 115 new tests green — `packages/schemas`
      10→18, `packages/flow-engine` 47→64 (including the confirm-loop and
      nested-path-resolution logic), `Backend/api` 303→393 (new
      `test_egress_guard.py`, `test_sql_guard.py`, `test_curl_import.py`,
      `test_db_connector_adapters.py` — the last one run for real against
      both a live Postgres and a live MySQL 8 container, proving bind-param
      SQL-injection safety empirically, not just by code review — plus
      substantial additions to `test_connector_adapters.py`,
      `test_connectors.py`, `test_call_analysis.py`, `test_forms.py`).
      `AI/agent`'s existing 7 tests still pass unchanged (the new `operation`
      parameter is additive/defaulted). Portal `npm run build` clean.
      Browser-verified live with Playwright against the real running backend
      (not mocked): created a
      real `database` connector against this environment's own dev Postgres,
      authored and saved a bind-parameterized query, browsed the live schema
      tree, ran the test console and got back real row data, built a Form
      with `date`/`email` fields and confirmed the type-specific validation
      UI (`allow_past`/`allow_future` toggles, `confirm` switch) renders
      correctly, and reproduced-then-fixed the delete-connector 500 live.
      `scripts/seed.py` now seeds a real "Booking intake" Form and a real
      `database` connector against this environment's own Postgres (one safe
      read-only saved query) — self-contained, zero external accounts needed,
      same spirit as every other seeded demo integration. See the phase doc's
      status note and this file's **Pending** section above for what's
      deliberately deferred (SQL Server/Oracle/MongoDB providers, a headers-row
      UI in the operations editor, click-to-map in the test console,
      DNS-rebinding protection, connection pooling, forms' "used by N flows").

- [x] **Phase 7 — Live Workflow Execution, In-Call Tools & Connector-Driven
      Actions** (2026-07-05) — closes the single biggest gap the earlier
      production-readiness review surfaced: `AI/agent/src/agent.py` no longer
      raises `NotImplementedError` for workflow-type flows — a new
      `WorkflowAssistant` drives `packages/flow-engine`'s `Engine` live
      through `Agent.llm_node`'s own documented override seam, verified with
      a fully offline `AgentSession()` + `session.run()` test (the SDK's real
      pipeline, text instead of audio — no LiveKit room needed, still gated
      on that pre-existing infra gap for an actual voice call). Knowledge
      and Lookup nodes are real — live and in the simulator alike, wired
      into the same `_search_kb_chunks`/`_dispatch` machinery so a tenant's
      preview matches what a caller gets. New `LookupNode` kind + `api_lookup`
      connector adapter (GET/POST, api_key/bearer/basic auth) answers the
      concrete "do you have a room for 2 on August 20th?" ask, with a
      timeout design that wraps only the adapter's network call
      (`_dispatch`'s new `timeout_seconds` param) so a slow API can never
      corrupt the surrounding DB transaction or leave a stuck `"queued"`
      row. Action nodes dispatch for real (`ActionRun.trigger="in_call"`,
      documented valid since Phase 3.4, never written until now) via a new
      `ActionDispatcher` engine seam; calendar invites are real `.ics` files
      attached to the existing `email_smtp` connector. `FlowVariable` gained
      `label`/`options`/`select`/`multiselect` — the "voice-filled intake
      form" — with a new `call_captures` table (RLS) pinning each
      submission to the exact `call_flows.id` version it was collected
      against; `RuntimeConfig` gained `tenant_name`/`call_flow_id` fields to
      make that possible (a gap the original plan hadn't anticipated — the
      agent only ever sees the resolved config, never queries Postgres
      itself). Five vertical templates (chess/sports academy, salon & spa,
      restaurant reservations, resort/boutique hotel, non-emergency clinic
      booking) ship in the template gallery, each exercising the same
      primitives to prove one engine generalizes across industries.
      Portal: Lookup node type in Flow Studio (connector picker, request/
      response-mapping editors), a typed intake-form variable editor
      (label + select/multiselect + options), a call-detail "Captured
      details" card, per-flow captures CSV export, and `api_lookup`
      connector creation in Settings. 151 new/changed tests across
      `packages/schemas` (10), `packages/flow-engine` (47),
      `Backend/api` (303, up from 274 — including a full RLS-isolation-suite
      run), and `AI/agent` (4 new offline `WorkflowAssistant` tests) — all
      green; portal build clean and browser-verified live (Playwright
      against the real backend: created a real `api_lookup` connector,
      picked the chess-academy template, confirmed the Lookup node and
      typed-variable editors render against real data, zero console
      errors). See `document/Phases/phase-7-live-workflow-execution-and-actions.md`'s
      status note for full detail and what's still deliberately deferred
      (the LLM-latency issue, live telephony infra, proactive hang-up after
      an `EndNode`, post-call LLM extraction backfill, live Google/Microsoft
      Calendar push).

- [x] **Phase 7 — TODO burn-down** (2026-07-05) — asked to go through this whole file
      and resolve what was actually resolvable, not just what was originally scoped as
      a "phase." No new phase doc exists for this (it's a backlog pass, not a planned
      feature phase) — everything below is real, tested code, not just re-labeling.
      - **`call_id` + provider-latency structured logging** (open since Phase 1) —
        already fully resolved by Phase 6's tracing/logging work; this was stale
        bookkeeping, not new code.
      - **Runtime-config latency benchmark** (phase-2 doc §7) — new
        `scripts/bench_runtime_config.py`, run for real against the live backend:
        cached p95 = 7.3ms (budget < 50ms), uncached p95 = 17.3ms (budget < 150ms).
        Both pass with real headroom.
      - **Second seeded tenant + provider-combo test** (phase-2 doc §7) —
        `scripts/seed.py` now seeds a second tenant on whisper STT + indic_tts TTS
        next to the first tenant's all-Sarvam config; new
        `tests/test_provider_combo.py` proves `GET /runtime-config` resolves each
        tenant's own provider choice from the DB (the dispatch logic itself was
        already covered by `AI/providers/tests/test_pipeline.py` — this closes the
        DB-layer gap specifically).
      - **Invoices: CSV export + mark issued/paid** — new
        `GET /admin/invoices/export.csv` and `PATCH /admin/invoices/{id}`
        (draft→issued→paid, one step at a time, audit-logged, 409 on invalid
        transitions), portal margin/invoices page wired with an Export CSV button
        and a per-row status action. 2 new backend tests.
      - **`/usage` chart CSV export** — new `GET /usage/daily/export.csv`, portal
        Export CSV button next to the range selector. 1 new backend test.
      - **`uvicorn --reload`'s wrong-interpreter bug — actually root-caused**, not
        just worked around: confirmed live as CPython's own documented Windows venv
        behavior (bpo-35797) interacting badly with uvicorn's WatchFiles supervisor
        — the respawned worker fails silently and the old worker keeps serving
        stale code with no error surfaced. Verified working alternative: driving
        uvicorn via the external `watchfiles` CLI instead of its own `--reload`
        flag restarts the whole OS process and sidesteps the bug entirely (verified
        with two live back-to-back edits). See `HANDOVER.md` §9 for the full
        writeup and the exact command.
      - **Telephony audio resampling upgraded to sinc-based** (`soxr`, libsoxr's
        Python bindings) — replaces the old repeat/average placeholder in
        `AI/services/telephony-gateway/audio_codec.py`. `upsample_pcm16`/
        `downsample_pcm16` kept their exact signatures so `bridge.py` needed no
        changes. The old tests asserted the *naive* implementation's exact
        artifacts (exact repetition/averaging) so they were rewritten to test the
        properties that actually matter for a real resampler (correct length, no
        int16 overflow, steady-state signal preserved away from filter edges) — 27
        telephony-gateway tests green (up from 24).
      - **Transcript-search highlighting** (phase-3.5 doc, flagged as not built) —
        the calls-list transcript search now carries its query into the call-detail
        link (`?hl=`), and the transcript panel highlights the matching substring
        (`<mark>`) plus scrolls to and rings the first matching bubble.
      - 278 backend tests green (up from 253 at the end of Phase 6), portal build
        clean. Everything above was exercised for real (live curl/pytest runs, an
        actual reproduced-then-fixed `--reload` bug, actual soxr output inspected),
        not just written and assumed correct.
      - **Deliberately not attempted** (either a genuine blocker needing a live
        account/legal decision, or large enough to warrant its own session rather
        than a backlog-burn-down pass): live voice execution of workflow-type flows,
        Connectors' live in-call dispatch, Flow Studio rename/duplicate, Knowledge
        Base URL ingestion, a formal Lighthouse run, custom-metric agent
        autoscaling, ALB/WAF/CloudWatch Terraform additions, a rolling-deploy
        mechanism for the app EC2 instance, and everything already listed in
        **Pending** below (payment gateway, legal sign-off, `terraform apply`, the
        LLM TTFT business decision, live-infra-dependent items).

- [x] **Phase 6 Observability, Security & Scale** (2026-07-05) — self-hosted-now /
      AWS-Terraform-ready-later, per an explicit user decision reconciling this phase's
      originally EKS-centric doc with the project's standing self-hosted-only
      constraint. **Observability**: structured JSON logging + request/tenant/call-id
      correlation (`Backend/api/app/logging_config.py`, `app/middleware.py` — a raw ASGI
      middleware, not `BaseHTTPMiddleware`, to keep contextvar propagation working);
      OpenTelemetry tracing in `Backend/api` (FastAPI auto-instrumented) *and*
      `AI/agent`/`AI/providers` (`call`→`stt`/`llm`/`tts` spans built from
      livekit-agents' own metrics, carrying real `ttft_s` per call — a live answer to
      the still-open Sarvam LLM-latency question, HANDOVER §4); Prometheus `/metrics` on
      Backend/api and telephony-gateway; `infra/observability/docker-compose.yml`
      (self-hosted OTel Collector+Tempo+Prometheus+Grafana, 2 dashboards) — all
      live-verified end-to-end (real trace in Tempo, real scraped metric in Prometheus,
      both dashboards load), not just started. **Security**: append-only `audit_log`
      table + `record_audit_event()` hooked into role/API-key/connector/DID/plan-change
      routes, `GET /audit-log` + portal Settings→Audit log tab (browser-verified,
      user-confirmed screenshot); rate limiting generalized to both login routes;
      security response headers; JWT/service-token current+previous rotation
      (`document/Runbooks/secret-rotation.md`); RLS suite finally wired into real CI
      (`.github/workflows/backend-ci.yml` at repo root — the only prior workflow was
      nested under `AI/agent/`, which GitHub Actions never actually reads for this repo);
      `app/object_storage.py` consolidation + per-tenant recording-retention job; 4
      runbooks + `scripts/offboard_tenant.py`. 274 backend tests green (up from 253),
      one real bug found+fixed in `app/rate_limit.py` (a rate limit captured statically
      at route-decoration time instead of read fresh per request). **AWS Terraform**
      (`infra/terraform/`): network/database/object_storage/iam/compute modules, 3
      environments (dev/stage/prod), `fmt`+`validate` all clean. Building this uncovered
      and fixed a second real, pre-existing bug unrelated to Phase 6's own new code:
      `AI/agent/Dockerfile` (written earlier) never actually built — `uv sync --locked`
      failed resolving its `../../packages/schemas` editable path dependency outside its
      own build context; fixed the same way as the new `Backend/api/Dockerfile` (repo
      root as context, mirroring the repo's relative directory layout inside the image).
      All four Dockerfiles (`Backend/api`, `UI/portal`, `AI/services/telephony-gateway`,
      `AI/agent`) actually `docker build`-verified in this session, not just written.
      See `document/Phases/phase-6-observability-security-and-scale.md`'s status note
      and `infra/terraform/README.md` for full detail and what's still deferred (no
      `terraform apply`, no domain/TLS/ALB/WAF/CloudWatch, no rolling deploy, CPU- not
      custom-metric agent autoscaling, transcript retention).

- [x] **Phase 5 Usage, Billing & Costs** (2026-07-04) — plans went from a seed-only
      table to real enforcement + margin control. **Platform-admin auth**: new
      `platform_admins` table (no RLS — the owner DB role is the only thing that can
      see it; enforcement is entirely `auth.require_platform_admin` at the app layer),
      structurally distinct `PlatformAdminClaims` JWT, portal section at
      `/platform-admin/*` (own cookie, own BFF proxy, own non-tenant layout — the
      "section inside UI/portal" option, picked by the user over a standalone app or
      backend-only). **`billing.assign_plan()`** is the single function both the
      manual-admin path (`POST /admin/tenants/{id}/plan`) and a stand-in
      payment-gateway caller go through, producing/superseding `subscriptions` rows;
      `Tenant.plan_id` kept in sync for existing readers. **Real enforcement**: Redis
      running counters (`app/usage_counters.py`) incremented from the existing
      usage-event/call-end ingest paths (idempotent against retried batches via
      `INSERT ... RETURNING`), checked against a Redis-cached plan-limits snapshot on
      both the runtime-config cache-hit *and* cache-miss path — 402 past 110% of
      whichever metric (minutes/STT/TTS) is highest, not just minutes. Soft-alert
      (80%) dispatch at ingest time, deduped via `usage_alerts`, through whichever
      email/webhook connector (Phase 3.4) the tenant has. **Margin report** (rate
      card + infra allocation split across active tenants) and **idempotent invoice
      generation** (nightly-on-the-1st + on-demand), plus a manual
      `scripts/reconcile_usage.py` vendor-drift check. **TTS caching**
      (`AI/providers/.../tts_cache.py`) wraps any provider's non-streaming
      `synthesize()` path only — `.stream()` (the latency-critical live-conversation
      path) is an untouched passthrough, deliberately not touched given §4's LLM
      latency issue is still this project's biggest open risk. 36 new backend tests
      (253 total) + 7 new AI/providers tests (11 total), portal build clean,
      browser-verified end-to-end in both themes with zero console errors. Two real
      bugs found and fixed during this session's own verification: `auth.decode_jwt`
      raised an unhandled 500 (not a clean 401) on a structurally different JWT shape
      until hardened, and the dev backend process was serving pre-Phase-5 code
      (stale process, not `--reload` — see the recurring gotcha below) until
      restarted. See `document/Phases/phase-5-usage-billing-and-costs.md`'s status
      note for what's still deferred (real payment gateway, alert retry/dead-letter,
      invoice UI actions, measured infra cost).

- [x] **Phase 4 Telephony** (2026-07-04) — Indian PSTN calls, SMS, and WhatsApp on
      Plivo (revised mid-build from an original Exotel-first, SIP-trunk-first
      design — see the phase-4 doc's status note for the provider research and
      why). The load-bearing fix: **real per-call routing** — `AI/agent`'s
      `agent.py` no longer hardcodes a single demo tenant/endpoint; it reads
      `entry_point`/`tenant_id` off the LiveKit room's own metadata
      (`CallContext.from_room()`), which `/embed-tokens` now also sets
      best-effort, and `GET /runtime-config` can resolve by `entry_point` alone
      when the tenant isn't known a priori (PSTN's whole premise). New
      `did_pool` table (platform-owned number inventory, race-safe assign/
      30-day-cooling-off release), `POST /outbound-calls` (real Plivo Call API,
      per-tenant concurrency cap), `plivo` SMS/WhatsApp connector providers, and
      a new self-hosted `AI/services/telephony-gateway` (bidirectional Plivo
      audio streaming <-> LiveKit room bridge, dependency-free μ-law codec, 24
      passing tests). 20 new backend tests, 217/217 total green. Portal:
      Settings → Phone Numbers (claim/release), Endpoints' "Phone number" kind
      is real now instead of a disabled "Coming soon" button — both
      browser-verified end-to-end including a real duplicate-address 409 catch.
      One real environment bug found and fixed during verification (unrelated to
      the phase's own code): `uvicorn --reload` was silently spawning its worker
      under the wrong Python interpreter on this Windows setup. See
      `document/Phases/phase-4-telephony-and-sip.md`'s status note for what's
      still deferred (no live Plivo account/LiveKit server to call-test against,
      no DTMF-to-transfer, no recording pipeline, no second trunk).

- [x] **Phase 3.5 Call Intelligence** (2026-07-04) — post-call LLM analysis
      (summary/sentiment/goal-achieved/tags) via `app/call_analysis.py`, wired
      directly into the agent's existing call-end report (`PATCH
      /internal/calls/{id}`) so a terminal call is analyzed and matching 3.4
      automations fire in the same request — no worker, no polling. `call_analyses`
      table + RLS, transcript full-text search (`transcript_q` on `/calls`, shared
      `or_tsquery()` helper extracted from 3.3's Knowledge Base search into
      `app/fts.py`). 18 new backend tests, 197/197 total green. Portal: call detail
      analysis card, Calls table sentiment/goal columns, a second debounced
      transcript-search box, dashboard "Needs attention" mini-list. Browser-verified
      end-to-end against real seeded data (added a negative-sentiment demo call +
      two `CallAnalysis` rows to `scripts/seed.py`), including the 501-safe
      "Re-analyze" error path (no Sarvam key configured in this deployment). See
      `document/Phases/phase-3.5-call-intelligence.md`'s status note for deviations
      (no worker/cap/truncation, no search highlighting, no digest email, no usage
      trend charts — tracked above).

- [x] **Phase 3.4 Connectors & Actions** (2026-07-04) — the agent (well, automations
      today — see the item above re: live in-call dispatch) can trigger real side
      effects. `connectors`/`action_runs`/`automations` tables with RLS; Fernet-
      encrypted credentials; real webhook (HMAC-signed) and email_smtp (`aiosmtplib`)
      adapters, Twilio SMS + Meta WhatsApp Cloud API adapters (both real, other SMS
      providers explicitly not implemented rather than guessed). **The core
      integration is real, not a demo:** `PATCH /internal/calls/{id}` — the agent's
      existing Phase 2 call-end report — now evaluates and fires matching
      automations through the real adapter; verified with an actual outbound call
      to a public echo endpoint, not just mocks. 34 new backend tests, 177/177
      total green. Portal: Settings → Connectors + Automations tabs, Flow Studio's
      Action node picks a real connector, call detail shows every `ActionRun`. See
      `document/Phases/phase-3.4-connectors-and-actions.md`'s status note for
      deviations (dry-run-only in-call dispatch, one action per automation, no
      dead-letter/retry).

- [x] **Phase 3.3 Knowledge Base** (2026-07-04) — tenant document collections ->
      parsed/chunked text -> Postgres full-text search (see the deviation item
      above this line for why FTS, not pgvector/embeddings). `kb_collections`/
      `kb_documents`/`kb_chunks` with RLS; parsers for txt/md/csv/pdf/docx/xlsx;
      `GET/POST /kb/collections`, `GET/POST /kb/documents`, `POST /kb/search`,
      `POST /kb/ask` (Sarvam-composed cited answers, gated 501-safe). 27 new
      backend tests, 144/144 total green. Portal `/knowledge` page: collections
      rail, drag-and-drop upload with live status, "Ask your knowledge" test
      panel. Flow Studio's Knowledge node now references real collections (see
      the item above re: engine execution still deferred). Two real bugs caught
      during this session's own verification: a SQLAlchemy `Computed()` gap that
      broke every chunk insert, and a proxy `.text()` body-forwarding bug that
      would have silently corrupted binary file uploads (PDF/DOCX/XLSX) — both
      fixed. See `document/Phases/phase-3.3-knowledge-base.md`'s status note.

- [x] **Phase 3.2 Flow Studio** (2026-07-04) — visual, step-based call-flow builder:
      new `packages/flow-engine` (validator + turn-based executor, 25 tests, no
      network), `call_flows.flow_group_id` lineage + per-lineage publish/repoint
      (resolves the "can a tenant have >1 published flow" product decision above —
      yes, different lineages publish independently), `POST /call-flows/validate` +
      `POST /call-flows/{id}/simulate` (text simulator, Redis session state), and a
      full `@xyflow/react` canvas in the portal (node palette, side-panel editors,
      live validation rail, autosave, simulator drawer, template gallery). 116/116
      backend tests green, portal build/typecheck clean, browser-verified. See
      `document/Phases/phase-3.2-flow-studio.md`'s status note for deviations
      (canvas edges are read-only/computed not hand-drawn; live voice execution
      of workflow flows deferred — see the item above this line).

- [x] **Phase 2 core backend** (2026-07-03) — Postgres + RLS, JWT/service-token auth,
      real runtime-config resolver, CRUD, internal endpoints, usage rollup, AI/agent
      wired end-to-end. See `document/Phases/phase-2-multitenant-backend.md`'s status
      note for exactly what's covered vs. deferred (the items above this line).

- [x] **Phase 3 portal & embed skeleton** (2026-07-03) — full `UI/portal` (8 pages) +
      `UI/embed` (widget loader + session page), 7 new backend routers, 55 new backend
      tests (100 total), browser-verified end-to-end against the real backend + seeded
      demo tenant. See `document/Phases/phase-3-portal-and-embed.md`'s status note for
      exactly what's covered vs. deferred (the LiveKit/object-storage-dependent items
      above this line).

- [x] **Phase 3.1 portal UX overhaul** (2026-07-04) — design system (brand tokens,
      dark mode, motion), app shell v2 (grouped/collapsible sidebar, ⌘K command
      palette, keyboard shortcuts, mobile drawer), every page in the phase-3 set
      rebuilt to a modern console standard (rich dashboard, TanStack-Table calls with
      search/sort/CSV, chat-bubble call detail, guided voice-config forms, card-grid
      flows/endpoints, polished test-agent/usage/settings). 3 new backend fields/params
      (`/me` email+tenant_name, `/calls` q=/sort=, `/calls/export.csv`), 5 new backend
      tests (105 total). One real bug found+fixed during verification: the command
      palette crashed on close (missing `cmdk` `<Command>` context provider). See
      `document/Phases/phase-3.1-portal-ux-overhaul.md`'s status note for full detail
      and deviations. Phase 3.2 (Flow Studio) onward tracked in
      `document/Phases/phase-3.x-roadmap.md`.

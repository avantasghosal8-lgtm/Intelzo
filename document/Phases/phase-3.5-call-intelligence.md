# Phase 3.5 — Call Intelligence (summaries, sentiment, goal scoring, alerts)

**Owner:** Backend engineer (+ light frontend)
**Duration:** 1.5–2 weeks
**Depends on:** worker from 3.3/3.4; Sarvam LLM key in Backend/api (added in 3.2);
3.4 connectors for alert delivery (alerts degrade gracefully to in-portal-only
without them)

---

## 1. Objective

Turn raw transcripts into answers to the questions every tenant actually asks:
*"What was this call about? Did it succeed? Which calls went badly, and can I hear
about those immediately?"* Post-call LLM analysis producing summary, sentiment,
goal-completion score, and auto-tags — plus transcript search and alert rules. This
is the analytics layer Retell ("Call Analysis"), Vapi ("Success Evaluation"), and
every serious competitor ships; it's also what makes the dashboard's "success rate"
tile real instead of a placeholder.

## 2. Post-call analysis pipeline

Worker job on call-ended (after transcript batch lands):

```
call_analyses (id, tenant_id, call_id UNIQUE, summary TEXT, sentiment
               positive|neutral|negative, goal_achieved BOOL NULL, goal_reason TEXT,
               tags TEXT[], extracted JSONB, model, prompt_version, created_at)
```

- One structured-output LLM call (Sarvam, existing provider) over the transcript +
  flow context. `goal_achieved` is judged **against the flow's `success_criteria`**
  (the 3.2 settings field built for exactly this); null when the flow defines none.
- `prompt_version` recorded so scores remain comparable when the analysis prompt
  evolves; deterministic re-run endpoint (`POST /calls/{id}/reanalyze`, admin) for
  backfills and prompt upgrades.
- Cost control: analysis runs once per call, token-capped (transcript truncation
  strategy for very long calls: head + tail + middle sample), per-tenant daily cap
  setting; skipped (not failed) for sub-10-second calls.
- Failure isolation: analysis failure never blocks anything else; status visible on
  the call detail page with a retry button.

## 3. Transcript search

`/calls` search upgraded from caller-substring to **full-text over transcripts +
summaries** (Postgres FTS, GIN-indexed on a materialized `tsv` column on transcripts;
no new infra). Query highlights matching utterances in the call detail view.

## 4. Alert rules

Extends 3.4's automations with analysis-condition triggers:
`WHEN analysis completes AND sentiment = negative [AND goal_achieved = false] THEN
email/WhatsApp/webhook …` with `{{call_summary}}`, `{{sentiment}}`,
`{{goal_reason}}` template variables. The flagship recipe seeded as a one-click
suggestion: *"WhatsApp me every angry caller within a minute of hang-up."*

## 5. Portal surfaces

- **Call detail:** analysis card at top — summary paragraph, sentiment chip,
  goal ✓/✗ with reason, tag chips, extracted variables table. (This page becomes the
  product's proof-of-value screen.)
- **Calls table:** sentiment + goal columns (sortable/filterable), tag filter.
- **Dashboard:** success-rate tile now computed from `goal_achieved`; new "needs
  attention" mini-list (recent negative/failed calls).
- **Usage/Analyze:** tag breakdown bar chart + sentiment trend line (dataviz-skill
  compliant), 7/30d.
- **Weekly digest** (via 3.4 email connector, opt-in per user): calls, minutes,
  success rate, top tags, worst call of the week with link.

## 6. Technical tasks

1. Migration `call_analyses` (+RLS) + transcripts `tsv` column/index.
2. Analysis job: prompt (versioned, in-repo), structured-output parsing with strict
   pydantic validation + one repair retry; unit tests on fixture transcripts
   (Hindi + English + code-switched) with a fake LLM; golden-file prompt tests.
3. Reanalyze endpoint, daily-cap setting, skip rules; pytest incl. RLS + idempotency
   (UNIQUE call_id).
4. FTS search param on `/calls` + highlight data on `/calls/{id}/transcript`.
5. Automation trigger extension + seeded suggestion recipes.
6. Portal surfaces (§5) + digest job.

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| Fixture-transcript suite (fake LLM) | schema-valid analyses; repair path covered; sub-10s calls skipped |
| Real-LLM smoke (5 seeded transcripts, incl. Hindi) | summaries factually consistent with transcript on human read; sentiment plausible |
| Goal scoring | booking-flow fixture where criteria met → true; unmet → false with reason citing the transcript |
| Idempotency | duplicate call-ended events → exactly one analysis row |
| Search | Hindi and English phrases both retrieve the right call; highlight offsets correct |
| Alert latency | negative-sentiment fixture call → alert action enqueued < 60 s after transcript lands |

## 8. Exit criteria

A tenant opens yesterday's calls, reads summaries instead of transcripts, filters to
"goal not achieved", finds the problem call in seconds via search, and has already
received a WhatsApp about it. Success-rate on the dashboard is a real, defensible
number a tenant could put in their own weekly review.

---

## Status note (2026-07-04)

Shipped, with the same "runs inline, no worker" scope decision carried through
3.3/3.4:

- **`call_analyses` table + RLS** (`unique` on `call_id`), `transcripts.tsv`
  (`Computed`, GIN-indexed) — migration `17059174a48f`.
- **`app/call_analysis.py`: `analyze_call(db, call)`** — one Sarvam structured-output
  call over the transcript, one JSON-repair retry. Skips (not fails) calls under 10s
  or with no transcript; returns `None` cleanly when `sarvam_api_key` is blank (501 at
  the route, same gating convention as every other optional-infra feature this
  session). `goal_achieved` is judged against the flow's `success_criteria` only when
  the call's flow is workflow-type and declares one — null otherwise, exactly as
  planned. Upserts on re-run (no duplicate rows across `POST /reanalyze` calls).
- **Wired into the real call-end path**, not a separate job: `PATCH
  /internal/calls/{id}` (the agent's existing call-end report) now runs
  `analyze_call` immediately when a call transitions to a terminal status, then
  evaluates 3.4's automations against the fresh analysis in the same request — a
  sentiment-triggered alert can fire off the very call that produced the sentiment,
  no polling or second round-trip needed.
- **Transcript search**: `transcript_q` param on `GET /calls` and `/calls/export.csv`,
  OR-semantics FTS via the shared `app/fts.py` helper (extracted from 3.3's Knowledge
  Base search, same `or_tsquery()` used by both now).
- **`GET /calls/{id}/analysis`** (404-if-none), **`POST /calls/{id}/reanalyze`**
  (admin, 501/422-gated) for backfills and retries.
- **Portal**: call detail analysis card (summary, sentiment chip, goal ✓/✗ + reason,
  tag chips, re-analyze button); Calls table sentiment/goal columns; a second,
  separately-debounced "Search transcript…" input on `/calls` (kept distinct from the
  existing caller-substring search — different semantics, not worth overloading one
  box); dashboard "Needs attention" mini-list (recent negative-sentiment or
  goal-not-met calls, computed from a wider recent-calls fetch rather than a
  dedicated backend filter — see deviations below).
- **18 new backend tests**, 197/197 total green. Portal typecheck + production build
  clean.
- **Browser-verified end-to-end against real seeded data**, not just mocks: added a
  third demo call (negative sentiment, unmet goal, English transcript with "refund")
  to `scripts/seed.py` alongside two `CallAnalysis` rows, then drove the real UI —
  dashboard's "Needs attention" surfaces exactly that call, the Calls table shows its
  Negative/✗ badges, "Search transcript…" for "refund" narrows to that one row, and
  the call detail page renders the full analysis card. Also verified the
  admin-facing "Re-analyze" button surfaces the 501 ("Sarvam LLM is not configured
  for this deployment") as a clean toast rather than a crash — this deployment has no
  Sarvam key in `Backend/api` by design (see `AI/agent`-vs-`Backend/api` credential
  separation noted in earlier phases), so the real-LLM path itself is
  structurally-complete-but-untriggered here, same status as `/test-agent`'s LiveKit
  connection.
- **One process-hygiene catch during verification, not a code bug**: the backend dev
  server had been started earlier in the session *without* `--reload`, so it was
  still serving a pre-3.5 build and returned `sentiment`/`goal_achieved` as `null`
  for every call. Restarting with `--reload` fixed it immediately — confirmed via a
  direct DB query (rows existed correctly) before concluding it wasn't a query bug.

**Deviations / deferred** (added to `TODO.md`):
- No background worker — analysis runs inline in the `PATCH /internal/calls/{id}`
  request, same as 3.3/3.4. Fine at current scale; a slow LLM call now sits in that
  request's latency budget.
- No per-tenant daily analysis cap, no long-transcript head/tail/middle truncation
  strategy — every transcript is sent whole. Matters once real call volume/length
  shows up.
- No highlight offsets on transcript search results (the doc's §7 asked for
  highlighted matching utterances in the call detail view) — search narrows the
  Calls table to the right call, but doesn't yet mark which line matched inside the
  transcript panel.
- No weekly digest email (doc §5) and no tag-breakdown/sentiment-trend charts on
  `/usage` (doc §5) — the dashboard's "Needs attention" list covers the
  highest-value part of §5 for this pass.
- "Needs attention" is computed by filtering a `page_size=50` recent-calls fetch in
  the dashboard's server component, not a dedicated backend query param — simplest
  correct thing at demo scale; would need a real filter (or a capped/indexed query)
  before that page size stops being "recent enough."
- Real-LLM smoke test (doc §7, 5 seeded transcripts incl. Hindi) not run — no Sarvam
  key configured in `Backend/api` this session; `test_call_analysis.py` covers the
  logic with a fake LLM instead, matching the pattern used throughout 3.2-3.5.

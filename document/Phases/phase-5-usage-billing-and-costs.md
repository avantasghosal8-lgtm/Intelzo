# Phase 5 — Usage Metering, Plans, Billing & Cost Model

**Owner:** Backend engineer (+ frontend for dashboard polish)
**Duration:** 2 weeks
**Depends on:** Phase 2 (usage_events pipeline), Phase 3 (usage UI), Phase 4 (call minutes from PSTN)
**Revised:** 2026-07-04 — added §3a (plan catalog + manual-to-gateway assignment
design, specified this session). Note before implementing: §5's `subscriptions`/
`invoices` schema is still accurate, but a few lines below (S3-backed TTS cache, SES
alerts, AWS Cost Explorer infra allocation) predate this project's self-hosted-only
constraint (see `HANDOVER.md` §1) and need the same kind of rethink Phase 4's provider
section got — self-hosted object storage already exists as a concept
(`Backend/api/app/settings.py`'s `object_storage_*`, from Phase 3) and is the right
thing to reuse for a TTS cache rather than inventing new AWS-flavored config; alerting
can go out over whichever connector (email/WhatsApp) Phase 3.4 already built rather
than SES specifically. Not rewritten line-by-line here since this phase hasn't started
yet — do that pass as part of implementation, the way each phase's own status note
has been doing.

---

## 1. Objective

Turn the raw usage pipeline into **plans, limits, and margin control**: per-tenant
metering aligned with how our vendors bill us (Sarvam STT per second, Bulbul TTS per
10k characters), plan enforcement, a tenant-visible usage dashboard, and an internal
cost/margin view that keeps every tenant at ≥ 30% gross margin.

---

## 2. Cost model per tenant (from Req.txt assumptions)

**Usage assumption:** 10 calls/day × 10 min/call × 30 days = **3,000 min = 50 h/month**.

| Cost line | Basis | Monthly (₹) |
|---|---|---|
| Sarvam STT | 50 h × ₹30/h (billed per second; STT runs on caller audio ≈ full call) | ~1,500 |
| Sarvam TTS (Bulbul) | agent speaks ≈ half the call: 1,500 min × ~900 chars/min ≈ 1.35M chars × ₹20/10k | ~2,700 |
| **Sarvam subtotal** | | **~4,200** |
| AWS share | shared stack (EKS nodes, RDS, Redis, LiveKit, NAT, S3) ÷ 3 tenants | ~4,600–4,800 |
| Misc (telephony rental, DID, support tooling, LLM if not bundled) | | ~1,000 |
| **All-in cost** | | **≈ 10,000** |

**Plan price ₹15,000/month → ≈ ₹5,000 gross profit ≈ 33% margin.**

Margin levers (in priority order):
1. **Tenant density** — AWS share is the biggest line and amortizes: at 6 tenants/stack
   the AWS share halves to ~₹2,400 and margin rises to ~50%. Phase 6 autoscaling work
   feeds this directly.
2. **Self-hosted STT** — routing high-volume tenants to in-VPC `faster-whisper-server`
   removes the ₹1,500 STT line at the cost of GPU/CPU node share (worth it above ~4–5
   tenants on whisper; the provider switch from Phase 1 makes this a config change).
3. **Indic-TTS for select languages** — same logic for the ₹2,700 TTS line where
   AI4Bharat quality is acceptable to the tenant.
4. **TTS caching** — hash(text+voice+lang) → S3; greetings and recurring phrases stop
   billing chars entirely (implemented this phase, easy 10–20% TTS reduction).

## 3. Plan definition

`plans` table (created in Phase 2) now gets logic:

```json
{ "name": "Standard", "price_inr_month": 15000,
  "included_call_minutes": 3000, "included_stt_seconds": 180000,
  "included_tts_chars": 1500000,
  "overage_policy": { "mode": "soft_then_hard",
      "soft_pct": 80,        // notify tenant + us
      "hard_pct": 110,       // runtime-config returns 402 → agent plays limit message
      "overage_rates": { "call_minute_inr": 4.0 } } }
```

Enforcement point is the **runtime-config API** — but note this is aspirational, not
already true: checked 2026-07-04, `GET /runtime-config`'s actual resolver
(`Backend/api/app/routers/runtime_config.py`) has no `limits` field and no `402`
path today, despite this doc originally assuming Phase 2 built it. This still needs
building from scratch: the resolver should check `usage_metrics_monthly` +
current-month running counters in Redis (`usage:{tenant}:{month}:{metric}`,
incremented on every usage event) so limits are near-real-time without hitting
Postgres on the hot path.

## 3a. Plan catalog management & manual-to-gateway-ready assignment (added 2026-07-04)

Today `plans` rows only exist via `Backend/api/scripts/seed.py` — there's no create/
edit API or UI at all, and no way to assign/change a tenant's plan except by hand in
Postgres. This is the first thing Phase 5 needs, and it should be built so that
"admin manually flips a switch after an offline payment" and "tenant self-serves a
real-time purchase through a payment gateway" are two callers of the *same* assignment
path, not two different implementations.

**Two separate concerns, two separate UIs:**

1. **Plan catalog CRUD** (add/edit/retire plan tiers — e.g. adding a "Premium" plan
   alongside "Standard"). This is a platform-operator action: tenants don't get to
   invent their own pricing tiers. `POST/PATCH /admin/plans`.
2. **Tenant plan assignment** (which plan a given tenant is actually on right now).
   *For this phase*, a platform operator does this by hand from an admin screen after
   confirming payment happened out-of-band (bank transfer, manual invoice — whatever
   the actual collection mechanism is before Razorpay or similar is integrated).
   `POST /admin/tenants/{id}/plan`.

**The part that actually matters for not redoing this work later:** both of the above
should funnel through one narrow function — something like
`assign_plan(tenant_id, plan_id, *, source: Literal["manual", "razorpay_webhook", ...], actor=...)`
— that creates/updates the tenant's `subscriptions` row (schema already sketched in
§5) and does nothing else provider-specific. The manual-admin-click path is: admin UI
→ this function, with `source="manual"`. A future payment gateway integration is:
webhook handler → this same function, with `source="razorpay_webhook"`. Whatever
enforces plan limits at the runtime-config hot path (§3) should read from the
`subscriptions` row this function produces, never from anything Razorpay-specific —
that's what makes swapping the trigger later a small change instead of a redesign.

**Open design gap to resolve before writing code, not after:** there is currently **no
platform-operator auth concept anywhere in this system.** Every JWT today
(`Backend/api/app/auth.py`) is scoped to exactly one tenant — `owner`/`admin`/`viewer`
claims all carry a `tenant_id`. A plan-catalog/assignment admin screen needs someone
who is explicitly *not* a tenant, acting across all tenants. Don't bolt this onto the
existing `require_role("owner")` pattern (that's inherently "owner of *a* tenant," a
different concept). The simplest correct shape: a separate `platform_admins` table +
its own login route (`POST /admin/auth/login`) issuing a JWT with a distinct claim
shape (no `tenant_id`, a `platform_admin` role) and its own `require_platform_admin`
dependency, gating a `/admin/*` router that's structurally separate from every
tenant-facing route. Decide this up front — retrofitting a cross-tenant admin identity
onto the existing auth module after the fact would touch far more surface area than
building it correctly the first time.

**Portal surface:** this is deliberately *not* part of `UI/portal` (that app is
per-tenant, every page in it assumes a logged-in tenant JWT). Either a new minimal
admin app, or — cheaper for v1 — a handful of routes gated behind the new
`platform_admin` auth inside a clearly-separated section. Don't guess which without
checking with the user; this is a real product-surface decision, not just an
engineering one.

## 4. Metering correctness (aligning with vendor bills)

- **STT seconds**: providers report per request (Phase 1 `UsageRecorder`); Sarvam bills
  per second — we accumulate exact seconds.
- **TTS characters**: count characters actually sent to synthesize (post cache-hit
  skip); Bulbul bills per 10k chars.
- **Call minutes**: `calls.duration_seconds` from lifecycle events (source of truth for
  plan minutes); telephony provider per-minute charges reconciled monthly against
  provider invoice.
- **Monthly reconciliation job**: compare our aggregates vs Sarvam dashboard/invoice;
  alert if drift > 5% (catches metering bugs before they become margin bugs).

## 5. API & schema additions

```sql
subscriptions   (id, tenant_id, plan_id, period_start, period_end, status)
invoices        (id, tenant_id, month, plan_amount_inr, overage_amount_inr,
                 line_items jsonb, status,            -- draft|issued|paid
                 issued_at, paid_at)
usage_alerts    (id, tenant_id, month, metric, threshold_pct, notified_at)
```

```
GET  /plan                          → tenant's plan, current usage %, projected month-end
GET  /usage?month=                  (Phase 2/3, now includes plan overlay + projections)
```
No `/v1/` prefix — none of the routes shipped in Phases 2–4 use one (`/auth/login`,
`/runtime-config`, `/calls`, etc. are all bare); matching what's already live rather
than forking the URL scheme this late.

**Platform-admin routes (§3a) — separate auth, separate router, not tenant-facing:**
```
POST   /admin/auth/login            → platform-admin login (new auth surface, §3a)
GET    /admin/plans                 → the full plan catalog
POST   /admin/plans                 → create a new plan tier
PATCH  /admin/plans/{id}            → edit a plan tier
POST   /admin/tenants/{id}/plan     → assign/override a tenant's plan (calls assign_plan(), §3a)
GET    /admin/margin?month=         → per-tenant: revenue, vendor cost (computed from
                                       usage × rate card), infra allocation, gross margin
```

Rate card lives in config (`vendor_rates.yaml`: sarvam_stt_inr_per_hour: 30,
sarvam_tts_inr_per_10k: 20, …) so price changes don't need code changes.

Payment collection is **manual invoicing** this phase (finance exports `invoices`,
plan activation happens through §3a's admin screen once payment lands); a real-time
payment gateway (Razorpay is the natural India-market default, not yet decided) is a
fast-follow that plugs into `assign_plan()` as a second caller, per §3a — the schema
here already supports it without changes.

## 6. Technical tasks

1. **Platform-admin auth** (§3a) — `platform_admins` table, `/admin/auth/login`,
   `require_platform_admin` dependency. Foundational; everything else in this list
   that starts with `/admin/` depends on it.
2. **Plan catalog + assignment** (§3a) — `/admin/plans` CRUD, `subscriptions` table,
   `assign_plan()` as the single narrow function both the manual-admin path and (later)
   a payment-gateway webhook call into, `/admin/tenants/{id}/plan` as its
   manual-admin-triggered caller.
3. Redis running counters incremented in the usage-event ingest path; monthly key expiry.
4. Plan enforcement in runtime-config resolver (soft alert at 80%, hard 402 at 110%),
   reading from the `subscriptions` row `assign_plan()` produces.
5. TTS cache: self-hosted-object-storage-backed (reuse `object_storage_*` settings,
   not a new AWS-specific config — see the revision note at the top of this doc),
   keyed hash(text, voice_id, language, model); provider wrapper checks cache before
   calling Sarvam/Indic-TTS.
6. Invoice generation job (1st of month): plan + overages → `invoices` draft.
7. Usage alerts → whichever connector (email/WhatsApp, Phase 3.4) the tenant already
   has configured, to the tenant owner + an internal notification for us.
8. `/admin/margin` view joining usage, rate card, and a per-stack infra cost constant
   (manually updated for now; automating this is a Phase 6 concern).
9. Portal: plan card on /usage (usage vs included, projection, overage notice).
10. Reconciliation script vs Sarvam invoice (manual run, month 1–2; then scheduled).

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| Non-platform-admin (a regular tenant JWT) hits any `/admin/*` route | 401/403, never a leak of another tenant's data |
| Platform admin creates a new plan tier, assigns it to a tenant via the manual-admin path | `subscriptions` row created with `source="manual"`; tenant's `/plan` immediately reflects it |
| A second `assign_plan()` call with a different `source` (simulating a future gateway webhook) | produces the same `subscriptions` shape — confirms the manual and gateway paths are genuinely interchangeable, not just in theory |
| Simulated month of usage events for a tenant | `usage_metrics_monthly`, Redis counters, and invoice draft all agree exactly |
| Tenant crosses 80% minutes | alert email + portal banner within 5 min |
| Tenant crosses 110% | next runtime-config returns 402; agent plays limit message; existing calls unaffected |
| TTS cache | repeated greeting bills 0 chars on second call; cache hit rate visible in metrics |
| Margin report vs hand-computed spreadsheet for 3 pilot tenants | matches to the rupee |
| Metering drift vs Sarvam invoice (pilot month) | < 5% |

## 8. Rollout

- Backfill `usage_metrics_monthly` from existing `usage_events` before enabling limits.
- Enable soft alerts first (2 weeks observation), then hard limits for new tenants,
  then existing tenants with notice.
- Exit criteria: first real invoice cycle completed for pilot tenants; margin report
  shows ≥ 30% for each; no metering drift alarms.

---

## Status note (2026-07-04)

**Done, all of it — this phase went from "next up" to fully built in one session,**
including the new §3a scope. 36 new `Backend/api` tests (217 → 253, all green) + 7 new
`AI/providers` tests (4 → 11, all green, AI/agent's own suite re-checked for
regressions), portal build/typecheck clean, browser-verified end-to-end (Playwright)
in both themes with zero console errors.

**§3a platform-admin auth, resolved as specified:** `platform_admins` table (no
`tenant_id`, no RLS — the only DB role that can even see it is the owner role;
enforcement is entirely at the auth layer via `auth.require_platform_admin`, mirroring
how tenant isolation is entirely at the RLS layer for everyone else), `POST
/admin/auth/login` issuing a structurally distinct `PlatformAdminClaims` JWT (no
`tenant_id` field — `auth.decode_jwt`/`decode_platform_admin_jwt` were hardened to
fail closed with a clean 401 on a cross-shape token instead of an unhandled 500, a
real gap this surfaced). Portal surface: a section inside `UI/portal` at
`/platform-admin/*` (own cookie `intelzo_platform_admin_session`, own BFF proxy, own
non-`AppShell` top-nav layout) — the user's own choice among three options offered,
picked over a standalone app or backend-only for this pass.

**`billing.assign_plan()` is real and is the only writer of `subscriptions`** — the
manual-admin path (`POST /admin/tenants/{id}/plan`) and a test standing in for a future
Razorpay webhook both call it with a different `source`, producing the identical
`Subscription` shape (phase-5 doc's own §7 test table, now a passing test:
`test_admin.py::test_a_second_assign_plan_call_with_a_different_source_produces_the_same_shape`).
`Tenant.plan_id` is kept in sync as a denormalized convenience (existing code —
`routers/usage.py`, `scripts/seed.py` — already read it directly) but `subscriptions`
is the actual status/history source of truth.

**Enforcement is real, not aspirational anymore:** Redis running counters
(`app/usage_counters.py`, `usage:{tenant}:{month}:{metric}`, ~62-day TTL, incremented
from `routers/internal.py`'s existing usage-event/call-end ingest paths — carefully
only for *newly inserted* rows via `INSERT ... RETURNING`, so a retried batch can't
double-count the counter even though Postgres itself was already idempotent).
`routers/runtime_config.py` checks a Redis-cached plan-limits snapshot
(`app/billing.get_plan_limits`, 5 min TTL + explicit invalidation on
`assign_plan`/plan edits) against those counters on **both** the cache-hit and
cache-miss path, returning 402 past `hard_pct` (default 110%, across whichever of
call-minutes/STT-seconds/TTS-characters is highest, not just minutes — a verbose
agent can blow a TTS budget without ever being near its minutes limit). Soft-alert
(80%) dispatch is checked at ingest time instead (that's when usage actually changes),
deduped via `usage_alerts`' unique constraint, and fires through whichever
`email_smtp`/`webhook` connector (Phase 3.4) the tenant already has configured —
`sms`/`whatsapp` connectors are skipped for this specific auto-alert because there's
nowhere in the schema to get a tenant owner's phone number from (email only).

**Margin report and invoicing are real**, reading a small `vendor_rates.yaml` (rate
card, per the doc's own suggestion) and a manually-updated `total_infra_cost_inr_month`
constant divided across currently-active tenants (the doc's margin lever #1,
computed rather than hardcoded per-tenant). Invoice generation
(`billing.generate_invoices_for_month`) is idempotent per tenant/month
(`uq_invoices_tenant_month`) and runs both nightly-on-the-1st (APScheduler, alongside
the existing rollup job) and on demand (`POST /admin/invoices/generate`, same
relationship `POST /internal/rollup` has to its own scheduled job).
`scripts/reconcile_usage.py` is a real, runnable manual script (drift-% alarm at >5%,
per §4) — it has no live Sarvam usage-export API to pull from automatically, so vendor
numbers are CLI args, matching §8's "manual this phase" rollout plan.

**TTS caching is real, built more conservatively than a first read of §2 lever 4
suggests:** `AI/providers/src/intelzo_providers/tts_cache.py`'s `CachingTTS` wraps
*any* provider's TTS instance but only intercepts the non-streaming `synthesize()`
path (used for fixed, one-shot strings like greetings — exactly what the doc means by
"recurring phrases"); `.stream()` is an untouched passthrough, so a provider using
true low-latency streaming synthesis for live conversational replies keeps its exact
existing behavior — deliberately not touching anything on the latency-critical path
given §4 of `HANDOVER.md` is *still* this project's single biggest open risk. Backed
by the existing self-hosted `object_storage_*` settings (blank = skip caching
silently, same gating philosophy as the object-storage recording feature, not a 501
since there's no HTTP framework here to return one). 11 offline tests, no real S3
needed.

**Self-hosted-only rewrite, done as flagged:** no AWS-specific naming anywhere in the
new code — infra allocation is a generic "shared stack cost" constant, TTS caching
reuses the existing self-hosted `object_storage_*` boto3-against-any-S3-compatible-
endpoint settings, alerting goes out over the existing Phase 3.4 connectors.

**What's still not built, deliberately, and why:**
- **No real payment gateway** (Razorpay or otherwise) — out of scope per the doc, and
  `assign_plan()`'s `source` parameter is the seam it plugs into later without a
  redesign, per the doc's own design intent. This remains the natural next step once a
  gateway account exists.
- **No background worker / retry / dead-letter for usage-alert dispatch or Redis
  counter increments** — consistent with this project's standing "no background
  worker anywhere in 3.2–3.5" decision (HANDOVER.md), carried into Phase 5. A failed
  alert dispatch is recorded (`ActionRun.status="failed"`) but never retried
  automatically.
- **Margin/infra-allocation numbers are estimates, not measured spend** — same
  caveat the original doc's cost model always had; automating this from real infra
  billing is Phase 6 scope.
- **`GET /plan`'s "projected month-end" is a linear day-of-month extrapolation** —
  simple and honest about being an estimate, not a forecast model.
- **Portal margin/invoices UI is read + generate-on-demand only** — no CSV export, no
  "mark invoice as issued/paid" UI action yet (those fields exist on the `Invoice`
  model/schema; a finance workflow to actually flip them is a natural small follow-up,
  not built this pass since the doc's own §5 says payment collection is manual
  invoicing/exports for now).
- **No live-Plivo-call test of enforcement** — same infra gap as every telephony
  item since Phase 4 (no LiveKit server/Plivo account in this environment); enforcement
  is verified against the real `/runtime-config` HTTP contract instead (which is what
  the telephony gateway and the embed widget both call).

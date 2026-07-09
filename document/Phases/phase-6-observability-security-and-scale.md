# Phase 6 — Observability, Security, Autoscaling & Environments

**Owner:** Infra/DevOps (+ all engineers for instrumentation in their components)
**Duration:** 2–3 weeks (hardening pass; instrumentation hooks were laid in earlier phases)
**Depends on:** Phases 1–5 in production-candidate state

---

## 1. Objective

Make the shared stack production-grade: full-trace observability of every call,
security hardening appropriate for tenant PII + call recordings, autoscaling that
protects the latency budget while maximizing tenant density (the #1 margin lever from
Phase 5), and clean dev/stage/prod separation.

---

## 2. Environments

| Env | Where | Purpose |
|---|---|---|
| dev | EKS `dev` namespace, small RDS instance, shared LiveKit-dev | day-to-day development; seeded tenants |
| stage | EKS `stage` namespace, prod-shaped config, test DIDs | pre-release validation, load tests, provider sandbox keys |
| prod | **separate EKS cluster + separate AWS account** (Organizations), Multi-AZ RDS | tenant traffic |

- Terraform workspaces per env; identical modules, sized differently.
- Promotion: image built once, promoted dev → stage → prod by tag (Argo CD app per env).
- Secrets: AWS Secrets Manager per env (Sarvam keys, LiveKit keys, DB creds, service
  tokens); no secrets in Helm values or env files.

## 3. Observability

**Correlation rule:** every log line, metric, and span carries `tenant_id` and
`call_id` (structured logging established in Phase 1).

- **Tracing:** OpenTelemetry SDK in agent + backend; spans per call:
  `call → turn[n] → stt / llm / tts / runtime-config`. Exported via OTel Collector
  (DaemonSet) → AWS X-Ray (or Grafana Tempo if we prefer self-hosted).
- **Metrics** (Prometheus on EKS → Grafana; critical ones mirrored to CloudWatch for alarms):
  - Voice quality: turn latency p50/p95 (per provider combo), first-audio latency,
    STT interim delay, TTS time-to-first-byte, turns per call, barge-in rate.
  - Platform: active calls, calls/min, agent worker saturation, LiveKit room count,
    runtime-config latency + cache hit rate, usage-event ingest lag.
  - Business: calls per tenant per day, minutes vs plan, error/abandon rate per tenant.
- **Logs:** Fluent Bit → CloudWatch Logs; retention 30 d (dev) / 90 d (prod);
  transcript text **never** logged at info level (PII — only IDs and lengths).
- **Dashboards:** per-tenant health, platform overview, provider latency comparison
  (Sarvam vs whisper vs Indic-TTS — feeds Phase 5 routing decisions).
- **Alarms (CloudWatch → SNS → Slack/PagerDuty):** turn-latency p95 > 2.5 s (5 min),
  failed-call rate > 2%, runtime-config 5xx, RDS CPU/storage, SIP trunk registration
  loss, usage-ingest lag > 60 s, Sarvam API error rate, monthly AWS spend anomaly.

## 4. Security hardening

- **Network:** LiveKit/SIP the only public media entry (NLB, static EIPs, provider IP
  allowlists); backend/portal behind ALB + WAF (rate limiting, common rule sets);
  whisper + Indic-TTS services **cluster-internal only**; egress via NAT with
  destination allowlist (Sarvam, telephony provider).
- **Data:** RDS + S3 encrypted (KMS); recordings bucket blocked-public with tenant-
  prefixed keys and presigned-URL-only access; per-tenant configurable retention for
  recordings/transcripts (default 90 d, S3 lifecycle + delete job); DPDP data stays in
  ap-south-1.
- **AppSec:** RLS test suite in CI on every migration (from Phase 2); dependency and
  container scanning (Dependabot + Trivy in CI); JWT rotation + short-lived embed
  tokens (Phase 3); service tokens scoped and rotated; admin endpoints on internal
  ingress + SSO only.
- **K8s:** NetworkPolicies between namespaces/services, non-root containers,
  read-only rootfs where possible, IRSA (no static AWS keys in pods), Pod Security
  Standards `restricted` for backend/portal (agent needs more for media).
- **Audit:** append-only `audit_log` table for config changes (who/what/when) —
  surfaced in portal settings for tenant owners.
- **Runbooks:** provider (Sarvam/telephony) outage, LiveKit node loss, RDS failover,
  key compromise, tenant offboarding (export + delete).

## 5. Autoscaling & cost control

Sizing signals come from the Phase 4 soak test (CPU/memory per concurrent call).

- **Agent workers:** HPA on active-jobs-per-worker (custom metric) — scale before
  saturation because a new pod takes ~30 s to accept jobs; min 2 replicas.
- **LiveKit:** vertical headroom first (media servers scale poorly horizontally
  mid-call); add nodes at ~60% sustained; SIP service pinned to static-EIP nodes.
- **Whisper/Indic-TTS:** scale-to-zero off-hours in dev; in prod, right-size to the
  tenants routed to them (Phase 5 margin lever) — a single GPU node is a step cost,
  only justified above the tenant-count breakeven computed in Phase 5.
- **RDS/Redis:** start `db.t4g.medium` Multi-AZ + `cache.t4g.small`; alarms on
  connections/CPU drive resize decisions.
- **Cost controls:** AWS Budgets per account with anomaly detection; Cost Explorer
  tags (`component`, `env`) so the per-stack infra constant in the Phase 5 margin
  report updates from real data monthly; Savings Plans for the steady-state node
  group once 3+ tenants are stable; S3 lifecycle (recordings → IA at 30 d, delete per
  retention policy); NAT traffic review (whisper in-VPC avoids STT egress entirely).
- **Tenant density target:** track cost-per-tenant monthly; the goal from Phase 5 is
  raising tenants-per-stack from 3 → 6+, which lifts margin from ~33% → ~50% without
  touching pricing.

## 6. Technical tasks

1. Prod AWS account + Terraform for prod cluster, Multi-AZ RDS, WAF, budgets/tagging.
2. OTel instrumentation in agent (span per turn/provider call) and backend middleware.
3. Prometheus + Grafana install; dashboards; CloudWatch alarm set + SNS routing.
4. Fluent Bit log pipeline + PII scrubbing filter (no transcript text at info level).
5. NetworkPolicies, IRSA migration, Trivy/Dependabot in CI, Pod Security Standards.
6. Retention/delete job for recordings + transcripts; tenant offboarding script.
7. HPA custom metric for agent workers; load test to 3× expected peak concurrent calls;
   record cost-per-tenant baseline.
8. Runbooks + on-call rotation setup.

## 7. Validation & exit criteria

| Check | Pass criteria |
|---|---|
| Chaos drill: kill an agent pod during 5 live calls | ≤ current-turn disruption; calls recover or fail cleanly with correct call rows |
| Load test 3× peak | latency budget held; HPA scales; no 5xx on runtime-config |
| RDS failover drill (stage) | backend recovers < 60 s, no data loss |
| Trace completeness | random sampled call shows full span tree with tenant_id |
| Security review checklist (network, IAM, RLS, secrets, S3) | all items green; pen-test scheduled |
| Cost report | cost-per-tenant computed from tags matches Phase 5 model within 15% |

Exit: production cluster serving pilot tenants with alarms quiet for two consecutive
weeks and a monthly margin/cost report generated from live data.

---

## Status note (2026-07-04/05)

**Built this session, self-hosted-now / AWS-ready-later split** — this doc's body above
is written entirely in AWS/EKS terms (X-Ray, CloudWatch, ALB+WAF, IRSA, HPA), which
conflicted with the project's standing "self-hosted only, AWS deferred" decision
(HANDOVER.md §1). Raised with the user directly; the answer: keep running self-hosted
locally, but prepare real Terraform for a future AWS deployment using plain EC2 (not
EKS/Kubernetes) + S3 + RDS. Both halves got built for real this session, not just one:

**Observability (§3), fully live-verified, not just written:**
- Structured JSON logging (`Backend/api/app/logging_config.py`) + request-id/tenant-id/
  call-id correlation via a raw ASGI middleware (`app/middleware.py` —
  deliberately *not* `BaseHTTPMiddleware`, which runs the downstream app in a separate
  task in recent Starlette and breaks contextvar propagation into route handlers). Fixes
  this doc's premise being wrong: "structured logging established in Phase 1" was only
  ever true for `AI/agent`'s LiveKit-native `ctx.log_context_fields`, never built for the
  FastAPI backend until now.
- OpenTelemetry tracing: `Backend/api` (FastAPI auto-instrumented + a manual span around
  `/runtime-config`'s cache-hit/miss), and — the more consequential half —
  `AI/agent`/`AI/providers` now emit a `call` span with `stt`/`llm`/`tts` child spans
  built from livekit-agents' own `*Metrics` events (`intelzo_providers/tracing.py`),
  carrying `duration_s`/`ttft_s`/`ttfb_s` per provider call. This is a real, live answer
  to §4's still-open Sarvam LLM latency question (HANDOVER §4) — per-call `ttft_s` is now
  visible in Tempo, not just anecdotal. No-op by default (OTel's own no-op
  TracerProvider) until `OTEL_EXPORTER_OTLP_ENDPOINT` is set, same gating posture as
  `livekit_*`/`object_storage_*`.
- Prometheus metrics (`app/metrics.py`, `GET /metrics`): HTTP latency histogram
  (path-templated, not raw-path, to keep cardinality bounded), runtime-config cache
  hit/miss counter, `active_calls` gauge, usage-alert dispatch counter, usage-ingest-lag
  gauge; a matching `/metrics` on `AI/services/telephony-gateway` (active-stream gauge).
- **`infra/observability/docker-compose.yml`** — self-hosted OTel Collector + Grafana
  Tempo + Prometheus + Grafana (the doc's own parenthetical "Grafana Tempo if we prefer
  self-hosted" made real), two provisioned dashboards
  (`platform-overview.json`, `provider-latency-comparison.json`). **Verified live, not
  just started**: hit real backend routes, confirmed a real `runtime-config` trace (root
  span + child span, correct attributes) in Tempo via its search API; confirmed
  `runtime_config_cache_lookups_total` scraped into Prometheus with a real value;
  confirmed both dashboards load with all panels via Grafana's own API. Also directly
  exercised `intelzo_providers.tracing`'s exact span-construction functions
  (`start_call_span`/`record_stage_span`/`end_call_span`) against the live collector,
  confirming a 4-span trace (call+stt+llm+tts) with correct reconstructed timing — the
  same functions `AI/agent/src/agent.py` calls, verified for real since no LiveKit
  server/console-mode audio device was available in this environment to drive it through
  an actual call.

**Security hardening (§4):**
- **`audit_log` table** (new, RLS-scoped, append-only via DB grant — `SELECT, INSERT`
  only, no `UPDATE`/`DELETE` for `app_user`/`service_user`) + `app/audit.py`'s
  `record_audit_event()` helper, hooked into the security/compliance-relevant mutations
  (user role changes, API key issue/revoke, connector create/update/delete incl.
  credential changes, embed allowed-origins changes, DID claim/release, platform-admin
  plan assignment) — not literally every mutating route, an explicit scope line, same
  pattern Phase 3.4/3.5 used for their own partial coverage. `GET /audit-log`
  (owner-role) + portal Settings → Audit log tab, browser-verified end-to-end
  (user-confirmed screenshot: real entry, correct columns, dark theme, no visible
  errors) against the seeded demo tenant.
- Rate limiting generalized (`app/rate_limit.py`) from the embed-tokens-specific
  Redis-`INCR` pattern into a reusable IP-keyed dependency, applied to both login routes
  (previously unprotected against brute force). Baseline security response headers
  (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
  `Strict-Transport-Security`) added to every response via the same middleware as the
  logging correlation IDs.
- **JWT + service-token rotation**: `jwt_secret_previous`/`service_token_previous`
  settings, current-then-previous decode fallback (`auth.py`) — zero-downtime secret
  rotation, documented as a runbook (`document/Runbooks/secret-rotation.md`).
  `credentials_encryption_key` has **no** rotation support (flagged explicitly, not
  silently gapped — rotating it would break decryption of already-stored connector
  credentials without a migration step that doesn't exist).
- **RLS suite actually wired into CI** — real gap found this session: the only
  `.github/workflows/` anywhere in the repo was nested under `AI/agent/` (inherited from
  the upstream template it was forked from), and GitHub Actions only ever reads
  `<repo-root>/.github/workflows/`, so it never actually ran for this repo. New root
  `.github/workflows/backend-ci.yml` (Postgres+Redis service containers, migrations,
  full pytest incl. the RLS isolation suite), `.github/dependabot.yml` (uv + npm +
  github-actions ecosystems), `.github/workflows/terraform-ci.yml` (`fmt`+`validate`
  only, no credentials/apply).
- **Object storage consolidated** (`app/object_storage.py`, one `get_s3_client()`
  builder, dedupes what was only duplicated once so far — `routers/calls.py`) +
  **recording retention job** (`Tenant.recording_retention_days`, default 90, daily
  APScheduler job + `POST /internal/purge-recordings` on-demand trigger) — deletes S3
  objects and clears `recording_s3_key` past each tenant's own retention. Transcript
  retention deliberately **not** built (product decision, not an oversight — transcripts
  feed Call Intelligence search).
- Four runbooks (`document/Runbooks/`): provider outage, secret rotation, RDS failover
  (written for infra that doesn't exist yet, but real and ready), tenant offboarding +
  a new `scripts/offboard_tenant.py` (dry-run by default, FK-ordered delete across all 19
  tenant-scoped tables + S3 recordings).
- 274 backend tests green (up from 253), including a real bug caught and fixed during
  this session's own testing: `app/rate_limit.py`'s `limit_per_minute` was captured as a
  static value at route-decoration time (module import), so changing the setting later
  (including via test monkeypatching) had no effect — fixed by accepting a zero-arg
  callable that re-reads the setting per request.

**AWS Terraform (`infra/terraform/`), prepared not applied:**
- Modules: `network` (VPC, public+private subnets, NAT, security groups),
  `database` (RDS Postgres, `manage_master_user_password=true`, Multi-AZ toggle),
  `object_storage` (S3, lifecycle rules, KMS encryption, deny-insecure-transport
  policy), `iam` (least-privilege EC2 instance roles: S3, ECR pull, Secrets Manager
  read, SSM — no static AWS keys), `compute` (app EC2 instance running
  Backend/api+portal+telephony-gateway+Redis via a docker-compose rendered into
  user_data, plus an Auto Scaling Group of `AI/agent` workers, CPU-based scaling to
  start, plus 4 ECR repos). Three environments (`dev`/`stage`/`prod`), each an
  independent root module with its own sizing (prod: Multi-AZ RDS, one NAT per AZ,
  ASG min 2).
- **`terraform fmt` + `terraform init -backend=false` + `terraform validate` all pass
  clean for every environment** — a real bug was caught and fixed this way: a
  user_data shell-script template's own comment happened to contain a literal
  `${...}` sequence, which Terraform's `templatefile()` tried to parse as an
  interpolation and failed on (fixed by rewording the comment, not by suppressing
  the error).
- **A second real, pre-existing bug found and fixed as a direct consequence of this
  Terraform work**: `AI/agent/Dockerfile` (written in an earlier session, not part of
  Phase 6's own new code) never actually worked — built with `AI/agent/` as its own
  context, `uv sync --locked` fails on `path could not be normalized:
  /app/../../packages/schemas` because that path reaches outside the build context.
  This was undiscovered until this session because nothing had ever actually built that
  image (no CI step builds/pushes it). Fixed the same way as the new
  `Backend/api/Dockerfile` (also written this session, for the same underlying reason):
  build with the repo root as context, mirror the repo's own relative directory
  structure inside the image so the editable-install path references stay valid.
- **A third bug, in `UI/portal/Dockerfile`**: `npm run build` failed inside the image
  ("Cannot find module '../lightningcss.linux-x64-gnu.node'"). First hypothesis (a
  cross-platform npm-optional-dependency lockfile issue, "fixed" by switching `npm ci`
  to `npm install`) turned out to be wrong — re-diagnosed with a throwaway debug image
  that isolated just the install step, which showed `node_modules/@tailwindcss/` was
  completely empty. **Actual root cause**: `ENV NODE_ENV=production` was set in the
  shared base stage, and npm silently skips `devDependencies` entirely whenever
  `NODE_ENV=production` is set at install time — `@tailwindcss/postcss` (which pulls in
  `lightningcss`) lives in `package.json`'s `devDependencies`, needed by `next build`
  even though `next start` doesn't need it. Fixed by moving `NODE_ENV=production` to
  only the final runtime stage, keeping `npm ci` (the more correct, reproducible
  choice) in the build stage.
- All four Dockerfiles (`Backend/api`, `UI/portal`, `AI/services/telephony-gateway`,
  `AI/agent`) were actually built successfully with `docker build` in this environment
  — not just written and assumed correct.
- **Not built, deliberately** (see `infra/terraform/README.md`'s own "not built this
  pass" section for the full list): no actual `terraform apply` (no AWS account/
  credentials in this environment — this is the user's own infra to stand up on their
  timeline, same posture as LiveKit/Plivo), no domain/TLS/ALB/WAF, no CloudWatch
  alarms/SNS/AWS Budgets, no rolling-deploy mechanism for the single app instance, no
  custom-metric agent autoscaling (CPU-based only), `app_user`/`service_user` DB
  passwords still the hardcoded dev defaults from the initial migration (flagged
  explicitly in the user_data template, not silently shipped).

**What §7's exit criteria genuinely still need** (none of these were run — no live AWS
account, no LiveKit server, matching every other phase's telephony/infra limitation):
chaos drill, 3× load test, RDS failover drill, and a live-AWS cost report. Trace
completeness *was* verified, just not against a "random sampled call" in a real
production environment — against real local traffic instead.

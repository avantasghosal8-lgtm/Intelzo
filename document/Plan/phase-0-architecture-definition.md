# Phase 0 — Architecture Definition (Loops 1–4)

> Enterprise architecture review artifact. Source: `Documents/Req.txt`. This document
> is the detailed, rigor-checked companion to [00-architecture-overview.md](00-architecture-overview.md)
> — that file is the executive summary; this one shows the underlying math and
> justification, and is the reference for anyone questioning *why* a decision was made.
>
> Core stack under review: **FastAPI (async, Pydantic v2) · PostgreSQL + RLS · AWS EKS
> + GitOps/ArgoCD · Next.js (App Router, RSC, Tailwind)**.

---

## LOOP 1 — Architecture & Tech Stack Justification

### 1.1 Core architectural drivers (extracted from Req.txt)

| Driver | Evidence in Req.txt | Implication |
|---|---|---|
| **Hard tenant isolation** | "tenant-aware auth + row-level security" (l.128); AWS SaaS Architecture Fundamentals tenant-isolation whitepaper cited (l.145) | Shared-DB **pool** model, not silo-per-tenant — isolation enforced at the query layer via RLS, not app-code discipline alone |
| **Per-call runtime latency** | `GET /runtime-config?tenant_id=...&endpoint_id=...` fetched at call start (l.50–53), described as the recommended "dynamic per-call config" pattern for multi-tenant PSTN agents | This is the **one control-plane endpoint with a hard latency SLA** — it delays call pickup. Every other control-plane call (portal CRUD, usage) is not latency-critical |
| **Cost-driven shared infra** | 3 tenants sharing one AWS stack to hit ₹10k/tenant cost (l.209–213) | Infra must be horizontally poolable, not tenant-dedicated — rules out per-tenant clusters/DBs on cost grounds alone (quantified in Loop 3) |
| **Pluggable provider layer** | Sarvam primary + faster-whisper / Indic-TTS as swappable alternates (l.65–110) | Backend config schema and agent runtime must support per-tenant provider selection without redeploys |
| **India data residency** | AWS ap-south-1 hosting (l.15); DLT-compliant telephony providers (l.194) | Constrains region choice and where PII/recordings live; feeds RLS + storage design |

### 1.2 System architecture diagram

The system has **two distinct traffic planes**. Diagramming only the control plane
(`Next.js → ALB → EKS FastAPI → Postgres RLS`) would misrepresent the system — the
actual product spine is real-time voice media (LiveKit/SIP), which never touches
Postgres synchronously per turn. Both are shown so this stays architecturally honest.

```
CONTROL PLANE — tenant portal, config, usage
──────────────────────────────────────────────────────────────────
 Next.js (App Router / RSC)
        │  HTTPS
        ▼
 AWS ALB  (TLS termination, WAF)
        │
        ▼
 EKS — FastAPI pods (async, Pydantic v2)
        │  SET LOCAL app.tenant_id = <jwt.tenant_id>   (per-request, in-txn)
        ▼
 RDS PostgreSQL — RLS-isolated (shared DB, tenant_id on every row)


DATA PLANE — real-time voice (the actual product)
──────────────────────────────────────────────────────────────────
 Caller (PSTN via SIP trunk)   or   Browser (WebRTC, embed widget)
        │
        ▼
 LiveKit Server (self-hosted, EKS)  ──  livekit-sip (inbound/outbound)
        │  agent job dispatched on room create
        ▼
 Agent worker pod (EKS)
        │  1. GET /runtime-config  ──▶ [FastAPI pod above, Redis-cached, p95 < 50ms]
        │  2. STT ──▶ LLM ──▶ TTS      (Sarvam | faster-whisper | Indic-TTS)
        ▼
 Usage / call events ──async, write-behind──▶ FastAPI ingest ──▶ Postgres (RLS)
```

The only edge connecting the two planes is `/runtime-config` (cached read, never
blocks Postgres per-call) and async usage/call-event ingestion. This is what makes the
latency driver satisfiable: **RLS overhead is fully off the real-time turn loop.**

### 1.3 Tech stack decisions — justified against the risks above

| Layer | Choice | Mitigates | Justification |
|---|---|---|---|
| **Backend** | FastAPI, async, Pydantic v2 | Per-call latency; provider pluggability | Async I/O required because `/runtime-config` and usage ingestion are I/O-bound and adjacent to a latency-sensitive path; one Pydantic schema (`packages/schemas`) shared between the runtime-config response and the agent's `RuntimeConfig` consumer removes a class of backend/agent drift bugs |
| **Database** | PostgreSQL + RLS, shared/pool model | Hard isolation; cost-driven infra | RLS enforces isolation at the DB engine — a missed `WHERE tenant_id=` fails closed (0 rows), not open. Pool model is the only option compatible with the ₹10k/tenant cost target; a silo-per-tenant DB blows that budget on its own (quantified in Loop 3 §3.4) |
| **Infra** | AWS EKS + GitOps/ArgoCD | Cost-driven shared infra; residency | EKS lets agent workers, LiveKit, whisper/Indic-TTS, and FastAPI pods share node pools yet scale independently via HPA — required because voice-agent workers (concurrent-call bound) and web pods (request-rate bound) have unrelated scaling signals. ArgoCD gives auditable, reconcilable deploys, relevant since RLS policy changes ship through the same migration pipeline as app code |
| **Frontend** | Next.js App Router + RSC | Isolation (defense in depth) | RSC lets the portal fetch tenant-scoped data server-side without exposing a broad tenant-data API to the browser — reduces cross-tenant exposure surface at the frontend, complementing (not duplicating) RLS |

**Caveat carried forward:** RLS secures the *data layer*; the runtime-config hot path's
tenant isolation is enforced earlier, by service-token → tenant_id resolution and a
tenant-scoped Redis cache key, before RLS is ever involved. This is the agent's
non-JWT auth path and needs its own review — it isn't covered by "RLS handles it."

---

## LOOP 2 — Repo-Reuse Matrix & Monorepo Layout

### 2.1 Repo-Reuse Matrix

| Repository | Current Tech | Action | Justification / Risk |
|---|---|---|---|
| [`livekit/agents`](https://github.com/livekit/agents) | Python SDK | **Keep** (dependency, not forked) | Underlying framework we build on, not a codebase we modify. Risk: version pinning required — breaking changes across LiveKit releases must be caught in CI before they hit `AI/agent` |
| [`livekit-examples/agent-starter-python`](https://github.com/livekit-examples/agent-starter-python) | Python | **Refactor** (fork into `AI/agent`) | Turn-detection, background voice cancellation, structured logging, Docker scaffold save real weeks. Strip example providers (OpenAI/Cartesia/AssemblyAI), add runtime-config hook. Risk: forking means we don't inherit upstream fixes automatically — needs a quarterly diff-and-merge routine |
| [`livekit/livekit`](https://github.com/livekit/livekit) | Go (media server) | **Keep** (deploy unmodified via Helm) | Config-only, no source changes. Risk: self-hosting an SFU is an operational commitment — requires SRE competency in WebRTC/media-plane debugging, not just Kubernetes |
| [`livekit-examples/agent-starter-react`](https://github.com/livekit-examples) | Next.js | **Refactor** (fork into `UI/portal`) | LiveKit connection hooks, session UI, live-transcript components reused as the portal's "test your agent" page. Risk: this is a *seed*, not a portal — majority of portal screens (flows, voice-settings, usage, billing) are net-new work, don't under-scope this |
| [`livekit-examples/agent-starter-embed`](https://github.com/livekit-examples/agent-starter-embed) | Next.js | **Refactor** (fork into `UI/embed`) | Embed loader, floating button, popup voice UI, transcript rendering reused as-is. Risk: built around LiveKit's sandbox token model — token endpoint must be replaced with our tenant-scoped `/embed-tokens`, and origin-allowlisting added (doesn't exist upstream) |
| [`etalab-ia/faster-whisper-server`](https://github.com/etalab-ia/faster-whisper-server) | Python, OpenAI-compatible API | **Keep** (deploy unmodified in `AI/services/whisper`) | OpenAI-compatible endpoint means zero custom client code — point the existing OpenAI STT plugin shape at an internal base URL. Risk: GPU/CPU node cost is a step function, not linear; accuracy on 8kHz telephony audio (Phase 4) unverified until tested |
| [`nirnaim/faster-whisper-server`](https://github.com/nirnaim/faster-whisper-server) | FastAPI + Celery/Redis | **Defer / do not adopt yet** | Batch/queued transcription (voicemail, recording re-transcription) isn't needed for the real-time path. Revisit only if a batch STT use case appears — avoid adopting infra we don't yet need |
| [`AI4Bharat/Indic-TTS`](https://github.com/AI4Bharat/Indic-TTS) | FastPitch + HiFi-GAN checkpoints, training code | **Refactor** (wrap in `AI/services/indic-tts`) | Ships models and training code, **not** a deployable inference API — we own building the FastAPI serving wrapper. Risk: GPU inference cost only justified above the tenant-count breakeven computed in Loop 3; don't deploy this ahead of that number |
| WorkOS multi-tenant guide / AWS SaaS Architecture Fundamentals whitepaper | Docs only | **Reference** (no code) | Pattern reference for RLS + tenant-context design. Risk: none — informational only, cite in design reviews, nothing to vendor |

### 2.2 Monorepo directory layout

Per your direction, top-level component folders are named **`UI`**, **`Backend`**,
**`AI`** rather than generic `apps/*` names:

```
intelzo/
├── UI/
│   ├── portal/            # forked from livekit-examples/agent-starter-react
│   │                       # tenant admin portal — Next.js App Router, RSC, Tailwind
│   └── embed/              # forked from livekit-examples/agent-starter-embed
│                            # embeddable voice widget (publishes to CDN as widget.js)
│
├── Backend/
│   └── api/                # FastAPI control plane
│       ├── app/            #   tenants, users, voice_configs, call_flows,
│       │                   #   telephony_endpoints, calls, transcripts, usage, billing
│       └── alembic/        #   migrations (owns schema + RLS policy DDL)
│
├── AI/
│   ├── agent/               # forked from livekit-examples/agent-starter-python
│   │                        # LiveKit voice agent worker: STT → LLM → TTS loop
│   ├── providers/            # STT/LLM/TTS provider clients + interfaces
│   │                          # (Sarvam, faster-whisper, Indic-TTS) — imported by
│   │                          # AI/agent for inference and Backend/api for usage metering
│   └── services/
│       ├── whisper/          # deploy manifest for etalab-ia/faster-whisper-server
│       │                     #   (image pulled as-is, no source fork)
│       └── indic-tts/        # our FastAPI wrapper around AI4Bharat/Indic-TTS checkpoints
│
├── packages/
│   └── schemas/               # shared Pydantic v2 models — the RuntimeConfig contract
│                               #   consumed by BOTH Backend/api (producer) and AI/agent
│                               #   (consumer); this is what keeps FastAPI + agent in sync
│
├── infra/
│   ├── terraform/             # VPC, EKS, RDS, ElastiCache, S3, Secrets Manager
│   │                           #   per-env workspaces (dev/stage/prod)
│   └── helm/                  # LiveKit, livekit-sip, Backend/api, UI/*, AI/* charts
│                               #   + ArgoCD Application manifests (GitOps entry point)
│
└── .github/workflows/          # CI: lint, test, build, push to ECR
                                 #   ArgoCD watches image-tag bumps, no manual kubectl apply
```

**Consistency note:** Phase 1–6 documents already in this folder (written before this
naming convention was set) refer to `agent/`, `backend/`, `portal/`, `embed/`, `libs/`,
`services/` at the repo root. Mapping: `agent/` → `AI/agent`, `libs/intelzo-providers`
→ `AI/providers`, `backend/` → `Backend/api`, `portal/` → `UI/portal`, `embed/` →
`UI/embed`, `services/*` → `AI/services/*`. Recommend reconciling path references in
those docs at Phase 1 kickoff rather than leaving two conventions live — flagging here
rather than silently rewriting six already-approved documents.

---

## LOOP 3 — Pricing Assumptions & Cost Modeling

### 3.1 Financial constraints and scale assumptions (from Req.txt)

| Assumption | Value | Source |
|---|---|---|
| Calls per tenant | 10/day × 10 min × 30 days = 3,000 min/month (50 h) | l.209 |
| Sarvam STT | ₹30/hour, billed per second | l.69, 137 |
| Sarvam TTS (Bulbul v2/v3) | ₹15–30 per 10k characters | l.94, 138 |
| Sarvam cost/tenant | ≈ ₹4,200/month | l.210 |
| Req.txt's AWS assumption | EC2/ECS (not EKS!) — ₹4,600–4,800/tenant at 3 tenants/stack | l.15, 211 |
| Misc overhead | ≈ ₹1,000/month/tenant | l.212 |
| Plan price | ₹15,000/month/tenant | l.213 |
| Target margin | ≥ 30% gross | l.213 |

**Flag before modeling further:** Req.txt's infra line (l.15) specifies **EC2/ECS**,
and its ₹4,600–4,800/tenant AWS share is sized for that lighter platform. Loop 1
committed us to **EKS**, which carries a materially higher fixed floor (control plane
fee, node-group overhead, multi-service scheduling headroom). The rest of this loop
recomputes the AWS line item under our actual EKS footprint rather than inheriting
Req.txt's EC2/ECS-shaped number unchecked — this is the "ensure hosting assumptions
match the EKS + Postgres footprint" check Loop 3 was scoped to do.

### 3.2 AWS cost breakdown under EKS (shared stack, ap-south-1)

Indicative planning estimates (₹84/USD assumed) — **validate against AWS Pricing
Calculator / Cost Explorer before committing budget**; the point here is the
methodology and the resulting breakeven logic, not a vendor quote.

| Resource | Sizing (MVP-scale shared stack) | Est. USD/mo | Est. INR/mo |
|---|---|---|---|
| EKS control plane | 1 cluster, flat fee | $73 | ₹6,132 |
| Core worker nodes | 3× m6i.large (Backend/api, UI, misc system pods) | $246 | ₹20,664 |
| Media node | 1× c6i.xlarge (LiveKit SFU + livekit-sip, CPU-bound) | $149 | ₹12,516 |
| Agent worker nodes | 2× c6i.large, autoscaled 1–4 (`AI/agent`) | $148 | ₹12,432 |
| RDS Postgres | db.t4g.medium, Multi-AZ | $140 | ₹11,760 |
| ElastiCache Redis | cache.t4g.small (runtime-config cache) | $25 | ₹2,100 |
| NAT Gateway | 1 gateway + ~50GB egress | $45 | ₹3,780 |
| ALB | 1 ALB + LCUs | $20 | ₹1,680 |
| S3 | recordings/transcripts, < 100GB | $10 | ₹840 |
| CloudWatch | logs + metrics + alarms | $25 | ₹2,100 |
| **Total shared stack** | | **≈ $881** | **≈ ₹74,004/month** |

This excludes `AI/services/indic-tts` GPU nodes — deliberately, per the repo-matrix
note in Loop 2: that service is only worth deploying once tenant density justifies its
step cost (§3.5).

### 3.3 TCO vs. Revenue — mathematical model

Let **N** = number of tenants on the shared stack, **F** = fixed AWS cost, **v** =
variable cost per tenant, **p** = plan price.

```
F = ₹74,004/month                         (Table 3.2 total)
v = Sarvam (₹4,200) + Misc (₹1,000) + AWS variable growth/tenant (~₹100 storage/IOPS)
  = ₹5,300/tenant/month
p = ₹15,000/tenant/month

TCO(N)     = F + v·N            = 74,004 + 5,300N
Revenue(N) = p·N                = 15,000N
Profit(N)  = Revenue(N) − TCO(N) = 9,700N − 74,004
Margin(N)  = Profit(N) / Revenue(N)
```

**Breakeven (Margin = 0%):**
`9,700N = 74,004  →  N ≈ 7.63  →  8 tenants` to cover cost.

**Target margin (≥ 30%):**
```
(9,700N − 74,004) / 15,000N ≥ 0.30
9,700N − 74,004 ≥ 4,500N
5,200N ≥ 74,004
N ≥ 14.23  →  15 tenants
```

### 3.4 Reconciling with Req.txt's stated model

| | Req.txt (EC2/ECS-shaped) | This model (EKS-actual) |
|---|---|---|
| Tenants assumed for the ₹15k/30% claim | 3 | — (3 tenants under EKS is a **loss**, not 33% margin) |
| Fixed platform floor | ≈ ₹13,800–14,400/mo (implied, 3×₹4,600–4,800) | ≈ ₹74,004/mo |
| Tenants needed for breakeven | ~1–2 | 8 |
| Tenants needed for ≥30% margin | 3 (as stated) | 15 |

**This is the material finding of Loop 3:** choosing EKS over the EC2/ECS platform
Req.txt priced against is not cost-neutral. EKS is the right call for the scaling and
independent-workload-scheduling reasons in Loop 1 §1.3, but it moves the profitable
tenant-density threshold from 3 to roughly **15**. Two ways to reconcile, both worth
putting to the business owner rather than silently absorbing:

1. **Right-size the MVP stack** — drop Multi-AZ RDS, reduce to 1 core worker node + 1
   agent node during pilot (Phases 1–3, ≤3 tenants), accept lower availability
   short-term, revisit sizing at the Phase 6 autoscaling gate. This pulls F down
   substantially and gets closer to Req.txt's original 3-tenant economics.
2. **Treat early tenants as loss-leaders** — accept sub-30%-margin (even negative)
   economics for the first ~15 tenants as a deliberate customer-acquisition cost, on
   the basis that EKS's scalability pays off once density is reached and stays cheap
   per additional tenant thereafter (marginal cost per tenant beyond N=15 is just
   ₹5,300, not ₹5,300 + a fixed-cost share).

Recommendation: **option 1 for Phases 1–4** (matches Req.txt's original economics
during pilot), **transition to the full EKS footprint at Phase 6** once tenant count
is trending toward double digits — this is exactly where the Phase 6 autoscaling
document's "tenant density target: 3 → 6+" language already points, just now with the
harder number (15) attached instead of a soft one.

### 3.5 Cost per tenant: Postgres RLS (pool) vs. silo-per-tenant DB

| Model | DB cost driver | Cost per tenant at N=15 | Behavior as N grows |
|---|---|---|---|
| **Pool + RLS (chosen)** | 1 shared RDS instance (Multi-AZ, db.t4g.medium) amortized across all tenants | ₹11,760 ÷ 15 ≈ **₹784/tenant** | Marginal cost of tenant #16 ≈ storage/IOPS growth only (~₹50–100/mo) until an instance-class upgrade is needed — cost per tenant *falls* with scale |
| **Silo (1 RDS per tenant)** | N independent instances, smallest viable Multi-AZ (db.t4g.small) ≈ ₹8,000–9,000/mo each | **≈ ₹8,000–9,000/tenant** (fixed) | 15 tenants ≈ ₹120,000–135,000/month in DB cost alone — this single line exceeds the entire ₹74,004 EKS stack total and instantly breaks the ₹10,000 all-in-cost-per-tenant target on DB alone |

This is the number that makes RLS an economic requirement, not only a security best
practice — it directly substantiates the Loop 1 §1.3 database decision with math
instead of assertion. Silo isolation would need per-tenant pricing north of ₹20k/month
just to cover its own DB line, incompatible with this product's price point.

### 3.6 Usage metering alignment (unchanged from vendor billing units)

Metering must mirror how Sarvam actually bills, or the TCO model above drifts from
reality: STT metered in **seconds** (Sarvam bills per second within the ₹30/hour rate),
TTS metered in **characters** (billed per 10k chars). This was already the design in
`phase-5-usage-billing-and-costs.md` — Loop 3 confirms no change needed there, since
that document's metering granularity already matches the vendor's billing unit, which
is the prerequisite for the reconciliation job it describes (drift alarm at >5%).

---

## LOOP 4 — Roadmap, Team Responsibilities & Final Polish

### 4.1 Phase 0 → Phase 3 executive roadmap

This is a **compressed, milestone-level view**. The six detailed phase documents
already in this folder (`phase-1` through `phase-6`) remain the implementation-level
reference; the mapping below shows how they roll up into four business milestones.

| Milestone | Deliverables | Timeline | Dependencies |
|---|---|---|---|
| **Phase 0 — Architecture Definition** *(this document)* | Stack decisions justified; repo-reuse matrix; monorepo scaffolded (`UI/`, `Backend/`, `AI/`, `packages/`, `infra/`); cost model validated against actual EKS pricing; tenant-density target set (N=15 for 30% margin, right-sized MVP stack for Phases 1–4) | 1 week | None — gates everything else |
| **Phase 1 — Foundation / MVP** *(= detailed phase-1 + phase-2 docs)* | Single-tenant voice agent live on self-hosted LiveKit with pluggable STT/LLM/TTS (`AI/agent`, `AI/providers`); real multi-tenant backend with RLS, runtime-config API, usage-event ingestion (`Backend/api`) | 6–8 weeks | Phase 0 monorepo + infra scaffolding |
| **Phase 2 — Multi-Tenant Productization** *(= detailed phase-3 + phase-4 + phase-5 docs)* | Tenant portal + embeddable widget (`UI/portal`, `UI/embed`); Indian PSTN via SIP trunk (Exotel/MyOperator); usage metering, plan limits, billing, TTS caching | 8–10 weeks | Phase 1 backend + agent stable |
| **Phase 3 — Scale & Harden** *(= detailed phase-6 doc)* | Prod EKS cluster (full-size, per §3.4 option), OTel tracing, security hardening, autoscaling tuned to the N≈15 density target, dev/stage/prod separation | 2–3 weeks | Phase 2 feature-complete, pilot tenants live |

Right-sized MVP infra (§3.4 option 1) runs through Phase 1–2; the transition to the
full EKS footprint costed in §3.2 happens at the Phase 3 gate, once tenant count is
trending toward the N≈15 breakeven for target margin.

### 4.2 Team Responsibilities Matrix

The requested roles were Frontend Dev, Backend Dev, DevOps/SRE, and Data Engineer.
**Adding a fifth — AI/Voice Engineer** — because the STT→LLM→TTS pipeline and
provider abstraction is the single largest, most specialized body of work in this
system (all of `AI/agent` and `AI/providers`); folding it into "Backend Dev" would
understate it and misassign ownership. Flagging the addition rather than silently
absorbing it into an existing column.

| Workstream | Frontend Dev | Backend Dev | AI/Voice Engineer | DevOps/SRE | Data Engineer |
|---|:---:|:---:|:---:|:---:|:---:|
| Tenant data model & RLS policies | — | **Lead** | — | Support | Support |
| Runtime-config API (+ Redis cache) | — | **Lead** | Support | — | — |
| Voice agent pipeline (STT→LLM→TTS loop) | — | — | **Lead** | Support | — |
| Provider integrations (Sarvam, whisper, Indic-TTS) | — | Support | **Lead** | Support | — |
| Portal (`UI/portal`) | **Lead** | Support | — | — | Support |
| Embed widget (`UI/embed`) | **Lead** | Support | Support | — | — |
| Telephony / SIP integration | — | Support | **Lead** | **Lead** | — |
| Usage metering & billing | — | **Lead** | Support | — | **Lead** |
| Usage dashboards & margin reporting | Support | Support | — | — | **Lead** |
| EKS / infra / GitOps | — | — | — | **Lead** | — |
| Observability (OTel, dashboards, alarms) | — | Support | Support | **Lead** | Support |
| Security hardening (network, IAM, secrets) | — | Support | — | **Lead** | — |

### 4.3 Final polish — consistency review

Checked against the rest of the `document/` folder before filing this artifact:

- **Numbers reconciled**: the ₹4,200 Sarvam figure and ₹15,000 plan price match
  `phase-5-usage-billing-and-costs.md` exactly; only the AWS-share line item changes
  here (§3.4), and that document should be read as "the model, pending the EKS
  right-sizing decision made in §3.4 option 1."
- **Folder naming**: `UI/`, `Backend/`, `AI/` established as canonical in §2.2; phase
  1–6 docs still use the pre-consolidation names (`portal/`, `backend/`, `agent/`,
  `embed/`, `libs/`, `services/`) — mapping given in §2.2, reconciliation recommended
  at Phase 1 kickoff, not done retroactively here to avoid silently rewriting six
  already-reviewed documents in the same pass as introducing the new convention.
- **Tables and code blocks**: all fenced and rendered; no dangling references.
- **Open item carried to Phase 1 kickoff**: confirm with the business owner which
  §3.4 path (right-sized MVP vs. loss-leader-to-scale) is acceptable before infra
  Terraform is written, since it changes the Phase 1 node-group sizing directly.

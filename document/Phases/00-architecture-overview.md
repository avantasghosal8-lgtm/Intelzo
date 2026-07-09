# Intelzo — Architecture Overview & Delivery Roadmap

> Source of truth for requirements: `Documents/Req.txt`. This document set turns that
> requirements file into an implementation-ready development plan. One file per phase
> lives alongside this overview in `document/`.

---

## 1. What we are building

A **multi-tenant, multi-industry voice AI SaaS** for the Indian market:

- Tenants (clinics, real-estate agencies, service businesses, …) get an AI voice agent
  that answers/places phone calls and web voice sessions in Indian languages.
- Each tenant configures languages, voice, call flows, and telephony numbers from a
  self-service portal, and can embed a voice widget on their own website.
- We run **one shared stack** (LiveKit + agents + backend + Postgres) and isolate
  tenants logically (tenant_id + Postgres Row-Level Security), which is what makes the
  ₹15,000/month price point profitable (see Phase 5).

### Business/pricing assumptions (from Req.txt)

| Assumption | Value |
|---|---|
| Usage per tenant | 10 calls/day × 10 min/call × 30 days = 3,000 min (50 h)/month |
| Sarvam STT | ₹30/hour, billed per second |
| Sarvam TTS (Bulbul v2/v3) | ₹15–30 per 10k characters, 11 Indian languages, streaming |
| Sarvam cost per tenant | ≈ ₹4,200/month (STT + TTS) |
| AWS share per tenant | ≈ ₹4,600–4,800/month (3 tenants sharing one stack) |
| Misc overhead | ≈ ₹1,000/month |
| **All-in cost per tenant** | **≈ ₹10,000/month** |
| Plan price | ₹15,000/month → ≈ ₹5,000 gross profit (~33% margin) |

---

## 2. Target architecture

```
                         ┌──────────────────────────────────────────────────────┐
                         │                 AWS ap-south-1 (Mumbai)               │
                         │                                                      │
 PSTN (Exotel/MyOperator)│  ┌────────────┐   ┌──────────────────────────────┐   │
  ───── SIP trunk ───────┼─▶│ livekit-sip │──▶│        LiveKit Server        │   │
                         │  └────────────┘   │   (rooms, WebRTC SFU, SIP)    │   │
 Web embed widget        │                   └──────────┬───────────────────┘   │
  ── WebRTC ─────────────┼──────────────────────────────┘        ▲              │
                         │                                       │ agent joins   │
                         │  ┌────────────────────────────────────┴───────────┐  │
                         │  │  Voice Agent Service (Python, livekit/agents)  │  │
                         │  │  per-call: GET /runtime-config → build pipeline│  │
                         │  │  STT ──▶ LLM ──▶ TTS  (pluggable providers)    │  │
                         │  └───────┬──────────────┬──────────────┬──────────┘  │
                         │          │              │              │             │
                         │   Sarvam STT      Sarvam LLM     Sarvam Bulbul TTS   │
                         │   (or in-VPC      (or other      (or in-VPC          │
                         │   faster-whisper) chat LLM)      AI4Bharat Indic-TTS)│
                         │                                                      │
                         │  ┌──────────────────────────────┐  ┌─────────────┐   │
                         │  │  Control-Plane API (FastAPI) │◀▶│ RDS Postgres│   │
                         │  │  tenants, configs, flows,    │  │  (RLS)      │   │
                         │  │  runtime-config, usage       │  └─────────────┘   │
                         │  └──────────────▲───────────────┘  ┌─────────────┐   │
                         │                 │                  │ S3 (audio,  │   │
                         │  ┌──────────────┴───────────────┐  │ transcripts)│   │
                         │  │ Tenant Portal (Next.js)      │  └─────────────┘   │
                         │  │ + Embed widget (Next.js)     │  ┌─────────────┐   │
                         │  └──────────────────────────────┘  │ CloudWatch  │   │
                         │                                    └─────────────┘   │
                         └──────────────────────────────────────────────────────┘
```

### Components and the repos they start from

| Component | Base repo / tech | What we keep | What we replace |
|---|---|---|---|
| Voice Agent Service | [`livekit/agents`](https://github.com/livekit/agents) + [`livekit-examples/agent-starter-python`](https://github.com/livekit-examples/agent-starter-python) | AgentSession loop, turn detection, background voice cancellation, logging/metrics, Dockerfile | OpenAI/Cartesia/AssemblyAI plugins → Sarvam STT/LLM/TTS + self-hosted providers; add per-call runtime-config fetch |
| LiveKit media server | [`livekit/livekit`](https://github.com/livekit/livekit) (self-hosted) | Everything (config-only) | n/a — we configure WebRTC + SIP, no code changes |
| Self-hosted STT (optional) | [`etalab-ia/faster-whisper-server`](https://github.com/etalab-ia/faster-whisper-server) (OpenAI-compatible, streaming SSE) or [`nirnaim/faster-whisper-server`](https://github.com/nirnaim/faster-whisper-server) (FastAPI + Celery/Redis) | Whole server, deployed in-VPC | n/a — consumed via its OpenAI-compatible API |
| Self-hosted TTS (optional) | [`AI4Bharat/Indic-TTS`](https://github.com/AI4Bharat/Indic-TTS) (FastPitch + HiFi-GAN, 13 Indian languages) | Released model checkpoints | We wrap models in our own FastAPI inference service |
| Control-Plane API | New code: **Python 3.11 + FastAPI + SQLAlchemy + Alembic** | — | — |
| Tenant Portal | [`livekit-examples/agent-starter-react`](https://github.com/livekit-examples) (Next.js) | LiveKit connection handling, session UI, transcript view | Add config/analytics screens, our auth, our branding |
| Embed widget | [`livekit-examples/agent-starter-embed`](https://github.com/livekit-examples/agent-starter-embed) (Next.js embed button) | Embed loader, popup voice UI, transcript rendering | Token endpoint → our backend (tenant-scoped), theming per tenant |
| Telephony | LiveKit SIP + Exotel/MyOperator SIP trunk (Indian DIDs, DLT compliance) | — | — |

### Core technology choices

- **Languages**: Python 3.11 (agent + backend), TypeScript (portal + embed).
- **Backend framework**: FastAPI (async, same language as the agent → shared client libs
  for Sarvam and usage metering live in one internal package `intelzo-providers`).
- **DB**: PostgreSQL 15 on RDS, single shared database, **tenant_id on every row +
  Row-Level Security** (AWS SaaS "pool" isolation model).
- **Cache/queues**: Redis (ElastiCache) — runtime-config cache, rate limits, usage event buffer.
- **Object storage**: S3 — call recordings, transcripts, TTS cache.
- **Container platform**: EKS (one cluster; dev/stage as namespaces, prod separate cluster).
- **Observability**: OpenTelemetry → CloudWatch (logs/metrics/alarms) + Grafana dashboards.
- **CI/CD**: GitHub Actions → ECR → Argo CD (or `kubectl apply` in early phases).

### Repository layout (monorepo)

> Canonical layout as of Phase 0 (see [phase-0-architecture-definition.md](phase-0-architecture-definition.md)
> §2.2) — top-level component folders are `UI/`, `Backend/`, `AI/`. Phase 1–6 docs in
> this folder predate that naming and still say `agent/`, `backend/`, `portal/`,
> `embed/`, `libs/`, `services/`; see the mapping there before scaffolding the repo.

```
intelzo/
├── UI/
│   ├── portal/            # forked from agent-starter-react — tenant admin portal
│   └── embed/              # forked from agent-starter-embed — embeddable voice widget
├── Backend/
│   └── api/                # FastAPI control plane
├── AI/
│   ├── agent/               # forked from agent-starter-python, our provider plugins
│   ├── providers/            # shared Sarvam/whisper/indic-tts clients + usage metering
│   └── services/
│       ├── whisper/          # deploy config for faster-whisper-server (no source changes)
│       └── indic-tts/        # FastAPI wrapper around AI4Bharat Indic-TTS checkpoints
├── packages/
│   └── schemas/               # shared Pydantic v2 models (RuntimeConfig contract)
└── infra/                     # Terraform + Helm charts (EKS, RDS, S3, LiveKit, SIP)
```

---

## 3. Phased delivery roadmap

| Phase | Doc | Outcome | Est. duration |
|---|---|---|---|
| 1 | `phase-1-core-voice-agent.md` | Single-tenant voice agent on self-hosted LiveKit; pluggable STT/LLM/TTS (Sarvam primary, faster-whisper + Indic-TTS optional); runtime-config hook stubbed | 3–4 weeks |
| 2 | `phase-2-multitenant-backend.md` | Control-plane API: tenants, users, voice_configs, call_flows, telephony_endpoints, calls, transcripts, usage; Postgres RLS; real `GET /runtime-config` | 3–4 weeks |
| 3 | `phase-3-portal-and-embed.md` | Tenant admin portal (Next.js) + embeddable web voice widget | 3–4 weeks |
| 4 | `phase-4-telephony-and-sip.md` | Indian PSTN numbers (Exotel/MyOperator) → LiveKit rooms; inbound + outbound; tenant/endpoint mapping | 2–3 weeks |
| 5 | `phase-5-usage-billing-and-costs.md` | Metering (STT seconds, TTS chars, call counts), plans & limits, usage dashboard, cost/margin model | 2 weeks |
| 6 | `phase-6-observability-security-and-scale.md` | Production hardening: OTel tracing, alarms, security review, autoscaling, cost controls, dev/stage/prod | 2–3 weeks |

Phases 3 and 4 can run in parallel with separate owners once Phase 2 lands.

### Team responsibilities

| Role | Owns |
|---|---|
| **Voice-agent engineer (Python)** | `agent/`, `libs/intelzo-providers`, STT/LLM/TTS plugins, turn-taking quality, latency budget |
| **Backend engineer (Python)** | `backend/`, data model + RLS, runtime-config & usage APIs, billing logic |
| **Frontend engineer (TS)** | `portal/`, `embed/`, token endpoints integration, analytics UI |
| **Infra/DevOps** | `infra/`, EKS, LiveKit + livekit-sip deployment, RDS/S3/CloudWatch, CI/CD, SIP trunk config, cost monitoring |

---

## 4. Cross-cutting rules (all phases)

1. **Every DB row carries `tenant_id`**; every request path resolves tenant context
   before touching data; RLS is the enforcement backstop, not the only check.
2. **Every provider call is metered** — STT seconds, TTS characters, LLM tokens — via
   the shared middleware in `libs/intelzo-providers` (Phase 2/5).
3. **Providers are pluggable behind interfaces** (`STTProvider`, `TTSProvider`,
   `LLMProvider`) — Sarvam is primary; faster-whisper / Indic-TTS are drop-in
   alternates selected per tenant config (Phase 1).
4. **All infra in ap-south-1**, data stays in India (DPDP-friendly; DLT compliance for
   telephony handled with the provider in Phase 4).
5. **Latency budget for a voice turn: < 1.5 s p50 / < 2.5 s p95** (user stops speaking →
   agent audio starts). Each phase's testing plan measures against this.

# Phase 3.x — From Working Skeleton to Competitive Product

**Status:** proposed 2026-07-03 — all five sub-phases (3.1–3.5) shipped 2026-07-04.
See each sub-phase doc's own status note, and `TODO.md` for what's tracked as
deferred/pending out of this set.
**Depends on:** Phase 3 (portal + embed skeleton, done)
**Relation to Phase 4–6:** independent of telephony (Phase 4) except where noted;
billing stays Phase 5; hardening stays Phase 6.

---

## Why this exists

Phase 3 delivered a functionally complete but visually bare portal: every page is a
plain table/form, the flow "editor" is one system-prompt textarea, there is no way for
a tenant to give the agent their business knowledge (docs, price lists, FAQs), and the
agent can't *do* anything mid-call (send an email, raise a ticket, message on
WhatsApp). Competing platforms in 2026 — Retell (Conversation Flow), Vapi (Workflows),
Bland (Pathways), Synthflow, ElevenLabs Agents, Voiceflow — all ship four things we
lack:

1. a polished, modern console (this is table stakes for selling to businesses),
2. a **visual, node-based flow builder** with explicit conversation steps,
3. a **knowledge base**: upload PDFs/Word/Excel/URLs → agent answers from them (RAG),
4. **connectors & actions**: the agent triggers email/SMS/WhatsApp/webhooks/CRM
   during and after calls.

Phase 3.x closes that gap in five reviewable sub-phases, ordered so each ships value
alone and later ones plug into earlier ones' extension points.

## The sub-phases

| Doc | Scope (one line) | Duration | Hard deps |
|---|---|---|---|
| [phase-3.1](phase-3.1-portal-ux-overhaul.md) | Portal UX overhaul — design system, richer pages, zero schema changes | 1.5–2 wk | none |
| [phase-3.2](phase-3.2-flow-studio.md) | Flow Studio — visual node canvas, step-based flows, variables, text simulator | 3–4 wk | 3.1 (components) |
| [phase-3.3](phase-3.3-knowledge-base.md) | Knowledge Base — document upload → chunk → embed (self-hosted) → RAG tool | 2–3 wk | object storage up |
| [phase-3.4](phase-3.4-connectors-and-actions.md) | Connectors & Actions — email/SMS/WhatsApp/webhook, action nodes, automations | 2–3 wk | 3.2 (step model) |
| [phase-3.5](phase-3.5-call-intelligence.md) | Call Intelligence — post-call summaries, sentiment, goal scoring, alerts | 1.5–2 wk | 3.4 (for alerts) |

3.3 and 3.4 are independent of each other and can swap order or run in parallel.

## Standing constraints (apply to every sub-phase)

- **Self-hosted, no platform-level external dependency** (user decision, Phase 3).
  Everything new runs on the existing stack (Postgres, Redis, MinIO-compatible object
  storage, own GPU/CPU services under `AI/services/`). Where a *tenant-side* external
  service is unavoidable by nature (WhatsApp is Meta's network; SMS needs a
  DLT-registered aggregator in India), the tenant brings their own credentials and
  the doc says so explicitly — the platform itself gains no new SaaS dependency.
- **Backward compatibility:** existing `flow_json {type:"prompt"}` flows keep working
  untouched through every sub-phase.
- **License discipline:** new dependencies MIT/BSD/Apache only (the piper-tts GPL
  item in TODO.md stays the lone flagged exception).
- **Every sub-phase ends with the same gate Phase 3 used:** pytest green, `npm run
  build` clean, and a real Playwright browser pass against seeded data.

## Explicitly deferred out of 3.x

- Actual voice connectivity (needs self-hosted LiveKit — infra task in TODO.md).
- Telephony/PSTN (Phase 4) — the Flow Studio "Transfer call" node ships disabled
  until then.
- Billing UI (Phase 5), SSO/enterprise auth (Phase 6).
- Native marketplace connectors beyond the 3.4 core set (JIRA, Zoho, Google Sheets,
  Slack, Cal.com are specced as catalog entries on 3.4's framework, built on demand).

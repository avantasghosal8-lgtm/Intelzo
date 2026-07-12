"""Seed the demo tenant (document/Phases/phase-2-multitenant-backend.md §6
task 8): "Phase 1 agent must work unchanged against the real endpoint" —
this recreates exactly the config AI/agent/src/runtime_config.demo.json
hardcoded in Milestone A, so switching AI/agent over to a real HTTP call
requires no config changes, just a URL.

DEMO_TENANT_ID is a fixed, well-known UUID (not randomly generated) so
AI/agent can reference it deterministically without a lookup step — the
same value is used in AI/agent's runtime-config request once that's wired
up (see TODO.md).

Run: uv run python scripts/seed.py
Idempotent — safe to re-run (upserts by fixed IDs / unique constraints).
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime, timedelta

sys.path.insert(0, ".")

from sqlalchemy import select

from app import billing
from app.auth import hash_password
from app.crypto import encrypt_credentials
from app.db import owner_session
from app.kb_parsers import chunk_text
from app.settings import settings
from app.models import (
    Automation,
    Call,
    CallAnalysis,
    CallFlow,
    Connector,
    DidPool,
    Form,
    KbChunk,
    KbCollection,
    KbDocument,
    Plan,
    PlatformAdmin,
    TelephonyEndpoint,
    Tenant,
    Transcript,
    User,
    VoiceConfig,
)

DEMO_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
DEMO_VOICE_CONFIG_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
DEMO_CALL_FLOW_ID = uuid.UUID("00000000-0000-0000-0000-000000000003")
DEMO_ENDPOINT_ID = uuid.UUID("00000000-0000-0000-0000-000000000004")
DEMO_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000005")
DEMO_PLAN_ID = uuid.UUID("00000000-0000-0000-0000-000000000006")
DEMO_CALL_ID_1 = uuid.UUID("00000000-0000-0000-0000-000000000007")
DEMO_CALL_ID_2 = uuid.UUID("00000000-0000-0000-0000-000000000008")
DEMO_WORKFLOW_FLOW_ID = uuid.UUID("00000000-0000-0000-0000-000000000009")
DEMO_KB_COLLECTION_ID = uuid.UUID("00000000-0000-0000-0000-00000000000a")
DEMO_KB_DOCUMENT_ID = uuid.UUID("00000000-0000-0000-0000-00000000000b")
DEMO_CONNECTOR_ID = uuid.UUID("00000000-0000-0000-0000-00000000000c")
DEMO_AUTOMATION_ID = uuid.UUID("00000000-0000-0000-0000-00000000000d")
DEMO_CALL_ID_3 = uuid.UUID("00000000-0000-0000-0000-00000000000e")
DEMO_PSTN_ENDPOINT_ID = uuid.UUID("00000000-0000-0000-0000-000000000011")
# Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3a): a
# platform-admin login + a second catalog plan, so /platform-admin has more
# than one row to show and an assignment to actually change.
DEMO_ADMIN_ID = uuid.UUID("00000000-0000-0000-0000-000000000012")
DEMO_PLAN_PREMIUM_ID = uuid.UUID("00000000-0000-0000-0000-000000000013")

# Phase-2 doc §7 ("two tenants, different providers"): a second tenant on
# whisper STT + indic_tts (Piper) TTS, next to the first tenant's all-Sarvam
# config — proves GET /runtime-config resolves per-tenant provider choices
# from the DB, not just that build_pipeline()'s dispatch logic works in
# isolation (already covered by AI/providers/tests/test_pipeline.py).
SECOND_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000014")
SECOND_VOICE_CONFIG_ID = uuid.UUID("00000000-0000-0000-0000-000000000015")
SECOND_CALL_FLOW_ID = uuid.UUID("00000000-0000-0000-0000-000000000016")
SECOND_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000017")
SECOND_ENDPOINT_ID = uuid.UUID("00000000-0000-0000-0000-000000000018")
SECOND_ENTRY_POINT = "web_second_tenant"
SECOND_USER_EMAIL = "owner@second-demo.intelzo.in"
SECOND_USER_PASSWORD = "demo-password-change-me"

# Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §8): a
# reusable Form (attach-to-any-flow field list) and a `database` connector
# demonstrating the feature against this environment's own dev Postgres —
# self-contained, live-testable with zero external accounts, same spirit as
# every other seeded demo integration above. Only actually reachable when
# the operator has set EGRESS_GUARD_ALLOW_PRIVATE_NETWORK=true (blocked by
# default — see app/egress_guard.py); this row still seeds cleanly either
# way, it just won't test-run/schema-browse until that's opted into.
DEMO_FORM_ID = uuid.UUID("00000000-0000-0000-0000-000000000019")
DEMO_DB_CONNECTOR_ID = uuid.UUID("00000000-0000-0000-0000-00000000001a")

# Phase 4 (document/Phases/phase-4-telephony-and-sip.md §3): a couple of
# platform-pool DIDs so /settings' Phone Numbers tab and the Endpoints
# page's pstn_did creation flow have real data to render — one still free,
# one already assigned to the demo tenant with a live endpoint built on it.
DEMO_DID_AVAILABLE = "+911140000001"
DEMO_DID_ASSIGNED = "+911140000002"

DEMO_KB_DOCUMENT_TEXT = """\
Demo Clinic is open Monday through Saturday, 9 AM to 5 PM. We are closed on Sundays
and public holidays.

Consultation with a general physician costs 500 rupees. A specialist consultation
costs 1200 rupees. Follow-up visits within 7 days are free of charge.

We accept walk-ins, but booking an appointment in advance is recommended to avoid
waiting. Appointments can be booked by calling the clinic or through our website.

Parking is available directly behind the building, free for patients. The entrance
for the clinic is on the ground floor, wheelchair accessible.

For medical emergencies, please call 108 or visit the nearest hospital emergency
room directly — this clinic does not handle emergency cases.
"""

DEMO_ENTRY_POINT = "web_default"  # matches AI/agent's ENDPOINT_ID constant
DEMO_USER_EMAIL = "owner@demo.intelzo.in"
DEMO_USER_PASSWORD = "demo-password-change-me"
DEMO_ADMIN_EMAIL = "admin@intelzo.in"
DEMO_ADMIN_PASSWORD = "admin-password-change-me"
# Phase 3 (document/Phases/phase-3-portal-and-embed.md §4): the embed widget
# dev server's local origin — lets the Origin-allowlist check on
# POST /embed-tokens pass out of the box when testing the widget locally.
DEMO_EMBED_ALLOWED_ORIGIN = "http://localhost:3200"

DEMO_SYSTEM_PROMPT = (
    "You are the receptionist for a small Indian clinic. Greet callers warmly, "
    "answer basic questions about hours and services, and offer to take a message "
    "if you cannot help. Keep replies to one or two short sentences, suitable for "
    "being read aloud."
)
DEMO_GREETING = "नमस्ते! मैं क्लिनिक की रिसेप्शनिस्ट हूं। मैं आपकी कैसे मदद कर सकती हूं?"


async def seed() -> None:
    async with owner_session() as db:
        if await db.get(Plan, DEMO_PLAN_ID) is None:
            # Numbers from document/Phases/phase-5-usage-billing-and-costs.md's
            # cost model — gives /dashboard and /usage's "vs plan" UI real
            # data instead of just an empty state.
            db.add(
                Plan(
                    id=DEMO_PLAN_ID,
                    name="Standard",
                    price_inr_month=15000,
                    included_call_minutes=3000,
                    included_tts_chars=1_500_000,
                    included_stt_seconds=180_000,
                    overage_policy={
                        "soft_pct": 80,
                        "hard_pct": 110,
                        "overage_rates": {"call_minute_inr": 4.0},
                    },
                    is_active=True,
                )
            )
        # A second, pricier tier purely so the plan catalog (/platform-admin/
        # plans) isn't a single row and there's an actual choice to assign.
        if await db.get(Plan, DEMO_PLAN_PREMIUM_ID) is None:
            db.add(
                Plan(
                    id=DEMO_PLAN_PREMIUM_ID,
                    name="Premium",
                    price_inr_month=30000,
                    included_call_minutes=7000,
                    included_tts_chars=3_500_000,
                    included_stt_seconds=420_000,
                    overage_policy={
                        "soft_pct": 80,
                        "hard_pct": 110,
                        "overage_rates": {"call_minute_inr": 3.5},
                    },
                    is_active=True,
                )
            )

        existing_admin = await db.execute(select(PlatformAdmin).where(PlatformAdmin.id == DEMO_ADMIN_ID))
        if existing_admin.scalar_one_or_none() is None:
            db.add(
                PlatformAdmin(
                    id=DEMO_ADMIN_ID,
                    email=DEMO_ADMIN_EMAIL,
                    password_hash=hash_password(DEMO_ADMIN_PASSWORD),
                )
            )

        tenant = await db.get(Tenant, DEMO_TENANT_ID)
        if tenant is None:
            db.add(
                Tenant(
                    id=DEMO_TENANT_ID,
                    name="Demo Clinic",
                    slug="demo-clinic",
                    status="active",
                    plan_id=DEMO_PLAN_ID,
                    embed_allowed_origins=[DEMO_EMBED_ALLOWED_ORIGIN],
                )
            )
        else:
            # Backfill only — never overwrite values a real portal user may
            # have since changed via PATCH /tenant.
            if tenant.plan_id is None:
                tenant.plan_id = DEMO_PLAN_ID
            if not tenant.embed_allowed_origins:
                tenant.embed_allowed_origins = [DEMO_EMBED_ALLOWED_ORIGIN]

        await db.flush()  # Plan/Tenant rows must exist before assign_plan() can look them up
        if await billing.get_active_subscription(db, DEMO_TENANT_ID) is None:
            # Goes through the same billing.assign_plan() a platform admin's
            # manual click uses (document/Phases/phase-5-usage-billing-and-costs.md
            # §3a) — the demo tenant's subscription is real data, not a
            # hand-inserted row that happens to look like one.
            await billing.assign_plan(db, DEMO_TENANT_ID, DEMO_PLAN_ID, source="manual", actor="seed")

        existing_user = await db.execute(select(User).where(User.id == DEMO_USER_ID))
        if existing_user.scalar_one_or_none() is None:
            db.add(
                User(
                    id=DEMO_USER_ID,
                    tenant_id=DEMO_TENANT_ID,
                    email=DEMO_USER_EMAIL,
                    password_hash=hash_password(DEMO_USER_PASSWORD),
                    role="owner",
                )
            )

        if await db.get(VoiceConfig, DEMO_VOICE_CONFIG_ID) is None:
            db.add(
                VoiceConfig(
                    id=DEMO_VOICE_CONFIG_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="default",
                    # en-IN = the call's default/greeting language; STT runs
                    # saarika's language="unknown" per-utterance auto-detect
                    # and the agent retargets TTS mid-call when the caller
                    # switches to Hindi/Tamil (agent.py, 2026-07-12).
                    language="en-IN",
                    stt_provider="sarvam",
                    stt_params={"model": "saarika:v2.5", "language": "unknown"},
                    tts_provider="sarvam",
                    tts_params={"model": "bulbul:v2", "speaker": "anushka"},
                    llm_provider="anthropic",
                    llm_params={"model": "claude-haiku-4-5", "temperature": 0.4},
                    is_default=True,
                )
            )

        if await db.get(CallFlow, DEMO_CALL_FLOW_ID) is None:
            db.add(
                CallFlow(
                    id=DEMO_CALL_FLOW_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="default",
                    flow_group_id=DEMO_CALL_FLOW_ID,
                    version=1,
                    status="published",
                    flow_json={
                        "type": "prompt",
                        "system_prompt": DEMO_SYSTEM_PROMPT,
                        "greeting": DEMO_GREETING,
                    },
                )
            )

        # Phase 3.2 (document/Phases/phase-3.2-flow-studio.md §6 task 5): a
        # second, workflow-type flow next to the prompt-type "default" one —
        # seeded as a draft (not assigned to any endpoint) so it demos the
        # Flow Studio canvas/simulator on a real example without disturbing
        # the demo tenant's one live endpoint.
        if await db.get(CallFlow, DEMO_WORKFLOW_FLOW_ID) is None:
            db.add(
                CallFlow(
                    id=DEMO_WORKFLOW_FLOW_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="Appointment Booking",
                    flow_group_id=DEMO_WORKFLOW_FLOW_ID,
                    version=1,
                    status="draft",
                    flow_json={
                        "type": "workflow",
                        "settings": {
                            "persona_prompt": (
                                "You are Riya, the appointment-booking assistant for "
                                "{{tenant_name}}, a small Indian clinic. Be warm, brief, "
                                "and speak in short sentences suitable for being read "
                                "aloud."
                            ),
                            "success_criteria": "An appointment time was confirmed with the caller.",
                        },
                        "variables": [
                            {"name": "customer_name", "description": "Caller's full name", "required": True},
                            {"name": "preferred_time", "description": "Caller's preferred appointment time"},
                        ],
                        "nodes": [
                            {
                                "id": "start",
                                "kind": "start",
                                "greeting": "Hi, thanks for calling {{tenant_name}}! I can help you book an appointment.",
                                "position": {"x": 0, "y": 0},
                            },
                            {
                                "id": "collect_name",
                                "kind": "conversation",
                                "objective": "Find out what the caller needs and collect their name.",
                                "collect": ["customer_name"],
                                "position": {"x": 0, "y": 150},
                            },
                            {
                                "id": "route",
                                "kind": "decision",
                                "branches": [
                                    {"when": {"intent": "book_appointment"}, "to": "booking"},
                                    {"when": "default", "to": "faq"},
                                ],
                                "position": {"x": 0, "y": 300},
                            },
                            {
                                "id": "booking",
                                "kind": "conversation",
                                "objective": "Ask the caller what time works for their appointment.",
                                "collect": ["preferred_time"],
                                "position": {"x": -150, "y": 450},
                            },
                            {
                                "id": "faq",
                                "kind": "knowledge",
                                "collections": [],
                                "fallback": "end_faq",
                                "position": {"x": 150, "y": 450},
                            },
                            {
                                "id": "end_booking",
                                "kind": "end",
                                "closing": "You're all set, {{customer_name}} — see you at {{preferred_time}}!",
                                "outcome_tag": "booked",
                                "position": {"x": -150, "y": 600},
                            },
                            {
                                "id": "end_faq",
                                "kind": "end",
                                "closing": "Thanks {{customer_name}}, someone will follow up with you shortly.",
                                "outcome_tag": "faq_handled",
                                "position": {"x": 150, "y": 600},
                            },
                        ],
                        "edges": [
                            {"from": "start", "to": "collect_name"},
                            {"from": "collect_name", "to": "route"},
                            {"from": "booking", "to": "end_booking"},
                        ],
                    },
                )
            )

        # Phase 3.3 (document/Phases/phase-3.3-knowledge-base.md §6 task 8):
        # a small "Clinic info" collection with one document, so /knowledge's
        # "Ask your knowledge" test panel has something real to search on
        # instantly, without the tenant uploading anything first.
        if await db.get(KbCollection, DEMO_KB_COLLECTION_ID) is None:
            db.add(
                KbCollection(
                    id=DEMO_KB_COLLECTION_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="Clinic Info",
                    is_default=True,
                )
            )
        if await db.get(KbDocument, DEMO_KB_DOCUMENT_ID) is None:
            chunks = chunk_text(DEMO_KB_DOCUMENT_TEXT)
            db.add(
                KbDocument(
                    id=DEMO_KB_DOCUMENT_ID,
                    tenant_id=DEMO_TENANT_ID,
                    collection_id=DEMO_KB_COLLECTION_ID,
                    title="clinic-info.txt",
                    mime=".txt",
                    size_bytes=len(DEMO_KB_DOCUMENT_TEXT.encode("utf-8")),
                    status="ready",
                    chunk_count=len(chunks),
                )
            )
            await db.flush()  # KbChunk rows FK to this document — must exist first
            for i, chunk in enumerate(chunks):
                db.add(KbChunk(tenant_id=DEMO_TENANT_ID, document_id=DEMO_KB_DOCUMENT_ID, seq=i, text=chunk))

        # Phase 3.4 (document/Phases/phase-3.4-connectors-and-actions.md §6
        # task 7): a webhook connector pointed at a local echo endpoint (no
        # real credentials needed) plus one automation using it, so the
        # simulator's dry-run and the Settings → Automations page demo
        # without any tenant having to bring real credentials first.
        if await db.get(Connector, DEMO_CONNECTOR_ID) is None:
            db.add(
                Connector(
                    id=DEMO_CONNECTOR_ID,
                    tenant_id=DEMO_TENANT_ID,
                    type="webhook",
                    name="Demo webhook (httpbin echo)",
                    config={"url": "https://httpbin.org/post"},
                )
            )
        if await db.get(Automation, DEMO_AUTOMATION_ID) is None:
            db.add(
                Automation(
                    id=DEMO_AUTOMATION_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="Notify on failed calls",
                    trigger_filter={"status": "failed"},
                    connector_id=DEMO_CONNECTOR_ID,
                    action_template={"event": "call_failed", "caller": "{{caller_number}}"},
                    enabled=True,
                )
            )

        # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
        # §5/§8): a reusable "Booking intake" form (attachable from any
        # flow's conversation node) and a `database` connector pointed at
        # this environment's own dev Postgres, with one safe read-only
        # saved query — proves the whole DB-connector pipeline (schema
        # browser, bind-parameterized query, test console) live against a
        # real database with zero external accounts.
        if await db.get(Form, DEMO_FORM_ID) is None:
            db.add(
                Form(
                    id=DEMO_FORM_ID,
                    tenant_id=DEMO_TENANT_ID,
                    name="Booking intake",
                    description="Typical fields collected when a caller books an appointment.",
                    fields=[
                        {
                            "name": "customer_name", "type": "string", "label": "Full name",
                            "description": "The caller's name", "required": True, "options": [],
                        },
                        {
                            "name": "customer_phone", "type": "phone", "label": "Phone number",
                            "description": "", "required": True, "options": [], "confirm": True,
                        },
                        {
                            "name": "preferred_date", "type": "date", "label": "Preferred date",
                            "description": "", "required": True, "options": [], "allow_past": False,
                        },
                    ],
                )
            )
        if await db.get(Connector, DEMO_DB_CONNECTOR_ID) is None:
            db.add(
                Connector(
                    id=DEMO_DB_CONNECTOR_ID,
                    tenant_id=DEMO_TENANT_ID,
                    type="database",
                    name="Demo Postgres (this environment's own DB)",
                    config={
                        "provider": "postgres",
                        "host": "localhost",
                        "port": 5433,
                        "database": "intelzo",
                        "username": "app_user",
                        "read_only": True,
                        "allow_writes": False,
                        "queries": [
                            {
                                "name": "list_plans",
                                "sql": "SELECT name, price_inr_month FROM plans ORDER BY price_inr_month LIMIT :max_results",
                                "params": ["max_results"],
                                "is_write": False,
                            }
                        ],
                    },
                    credentials_encrypted=(
                        encrypt_credentials(json.dumps({"password": "app_user_dev_only"}))
                        if settings.credentials_encryption_key
                        else None
                    ),
                    credentials_preview="…only" if settings.credentials_encryption_key else "",
                )
            )

        if await db.get(TelephonyEndpoint, DEMO_ENDPOINT_ID) is None:
            db.add(
                TelephonyEndpoint(
                    id=DEMO_ENDPOINT_ID,
                    tenant_id=DEMO_TENANT_ID,
                    kind="web_embed",
                    address=DEMO_ENTRY_POINT,
                    voice_config_id=DEMO_VOICE_CONFIG_ID,
                    call_flow_id=DEMO_CALL_FLOW_ID,
                    direction="both",
                    status="active",
                )
            )

        # Two demo Call rows (+ one transcript) so Phase 3's /calls,
        # /dashboard, and /usage pages have real data to render instead of
        # an empty state — the demo tenant otherwise has zero calls until
        # someone runs the agent against the real backend (HANDOVER.md §5).
        now = datetime.now(UTC)
        if await db.get(Call, DEMO_CALL_ID_1) is None:
            started_1 = now - timedelta(hours=2)
            db.add(
                Call(
                    id=DEMO_CALL_ID_1,
                    tenant_id=DEMO_TENANT_ID,
                    endpoint_id=DEMO_ENDPOINT_ID,
                    direction="inbound",
                    caller_id="web-visitor",
                    callee_id=DEMO_ENTRY_POINT,
                    started_at=started_1,
                    answered_at=started_1 + timedelta(seconds=2),
                    ended_at=started_1 + timedelta(seconds=97),
                    duration_seconds=95,
                    status="completed",
                    outcome={"resolved": True, "reason": "answered clinic hours question"},
                )
            )
            db.add(
                Transcript(
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_1,
                    seq=1,
                    speaker="agent",
                    text=DEMO_GREETING,
                    language="hi-IN",
                )
            )
            db.add(
                Transcript(
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_1,
                    seq=2,
                    speaker="user",
                    text="आपका क्लिनिक कब खुलता है?",
                    language="hi-IN",
                )
            )

        if await db.get(Call, DEMO_CALL_ID_2) is None:
            started_2 = now - timedelta(days=1)
            db.add(
                Call(
                    id=DEMO_CALL_ID_2,
                    tenant_id=DEMO_TENANT_ID,
                    endpoint_id=DEMO_ENDPOINT_ID,
                    direction="inbound",
                    caller_id="web-visitor",
                    callee_id=DEMO_ENTRY_POINT,
                    started_at=started_2,
                    answered_at=started_2 + timedelta(seconds=1),
                    ended_at=started_2 + timedelta(seconds=41),
                    duration_seconds=40,
                    status="completed",
                    outcome={"resolved": True, "reason": "booked a callback"},
                )
            )

        # A third demo call with a negative outcome so Phase 3.5's sentiment/
        # goal columns, the dashboard's "needs attention" list, and transcript
        # search all have something real to render — without needing a live
        # Sarvam key for these two CallAnalysis rows (analyze_call itself is
        # gated 501-safe and unit-tested separately with a fake LLM).
        if await db.get(Call, DEMO_CALL_ID_3) is None:
            started_3 = now - timedelta(hours=5)
            db.add(
                Call(
                    id=DEMO_CALL_ID_3,
                    tenant_id=DEMO_TENANT_ID,
                    endpoint_id=DEMO_ENDPOINT_ID,
                    direction="inbound",
                    caller_id="+919876543210",
                    callee_id=DEMO_ENTRY_POINT,
                    started_at=started_3,
                    answered_at=started_3 + timedelta(seconds=2),
                    ended_at=started_3 + timedelta(seconds=63),
                    duration_seconds=61,
                    status="completed",
                    outcome={"resolved": False, "reason": "caller hung up frustrated"},
                )
            )
            db.add(
                Transcript(
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_3,
                    seq=1,
                    speaker="agent",
                    text=DEMO_GREETING,
                    language="hi-IN",
                )
            )
            db.add(
                Transcript(
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_3,
                    seq=2,
                    speaker="user",
                    text="This is the third time I'm calling about my refund and nobody has fixed it!",
                    language="en-IN",
                )
            )

        if await db.get(CallAnalysis, uuid.UUID("00000000-0000-0000-0000-00000000000f")) is None:
            db.add(
                CallAnalysis(
                    id=uuid.UUID("00000000-0000-0000-0000-00000000000f"),
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_1,
                    summary="Caller asked about clinic hours; agent answered directly from the knowledge base.",
                    sentiment="positive",
                    goal_achieved=True,
                    goal_reason="Caller's question was answered in the same turn, no follow-up needed.",
                    tags=["hours", "resolved"],
                    model="sarvam-demo-seed",
                    prompt_version=1,
                )
            )
        if await db.get(CallAnalysis, uuid.UUID("00000000-0000-0000-0000-000000000010")) is None:
            db.add(
                CallAnalysis(
                    id=uuid.UUID("00000000-0000-0000-0000-000000000010"),
                    tenant_id=DEMO_TENANT_ID,
                    call_id=DEMO_CALL_ID_3,
                    summary="Caller is following up on a refund for the third time and is visibly frustrated; agent could not resolve it on this call.",
                    sentiment="negative",
                    goal_achieved=False,
                    goal_reason="Refund was not processed or escalated during the call.",
                    tags=["refund", "complaint", "repeat-contact"],
                    model="sarvam-demo-seed",
                    prompt_version=1,
                )
            )

        if await db.get(DidPool, DEMO_DID_AVAILABLE) is None:
            db.add(DidPool(number=DEMO_DID_AVAILABLE, provider="plivo", monthly_cost_inr=800, status="available"))
        if await db.get(DidPool, DEMO_DID_ASSIGNED) is None:
            db.add(
                DidPool(
                    number=DEMO_DID_ASSIGNED,
                    provider="plivo",
                    monthly_cost_inr=800,
                    status="assigned",
                    assigned_tenant_id=DEMO_TENANT_ID,
                    assigned_at=now,
                )
            )
        if await db.get(TelephonyEndpoint, DEMO_PSTN_ENDPOINT_ID) is None:
            db.add(
                TelephonyEndpoint(
                    id=DEMO_PSTN_ENDPOINT_ID,
                    tenant_id=DEMO_TENANT_ID,
                    kind="pstn_did",
                    address=DEMO_DID_ASSIGNED,
                    voice_config_id=DEMO_VOICE_CONFIG_ID,
                    call_flow_id=DEMO_CALL_FLOW_ID,
                    direction="both",
                    status="active",
                )
            )

        # Second tenant — whisper STT + indic_tts (Piper) TTS, English —
        # see SECOND_TENANT_ID's comment above for why.
        if await db.get(Tenant, SECOND_TENANT_ID) is None:
            db.add(
                Tenant(
                    id=SECOND_TENANT_ID,
                    name="Second Demo Co",
                    slug="second-demo-co",
                    status="active",
                )
            )
            await db.flush()
        if await db.get(User, SECOND_USER_ID) is None:
            db.add(
                User(
                    id=SECOND_USER_ID,
                    tenant_id=SECOND_TENANT_ID,
                    email=SECOND_USER_EMAIL,
                    password_hash=hash_password(SECOND_USER_PASSWORD),
                    role="owner",
                )
            )
        if await db.get(VoiceConfig, SECOND_VOICE_CONFIG_ID) is None:
            db.add(
                VoiceConfig(
                    id=SECOND_VOICE_CONFIG_ID,
                    tenant_id=SECOND_TENANT_ID,
                    name="default",
                    language="en-IN",
                    stt_provider="whisper",
                    stt_params={"model": "Systran/faster-whisper-small"},
                    tts_provider="indic_tts",
                    tts_params={},
                    llm_provider="sarvam",
                    llm_params={"model": "sarvam-30b", "temperature": 0.4},
                    is_default=True,
                )
            )
        if await db.get(CallFlow, SECOND_CALL_FLOW_ID) is None:
            db.add(
                CallFlow(
                    id=SECOND_CALL_FLOW_ID,
                    tenant_id=SECOND_TENANT_ID,
                    name="default",
                    flow_group_id=SECOND_CALL_FLOW_ID,
                    version=1,
                    status="published",
                    flow_json={
                        "type": "prompt",
                        "system_prompt": "You are the receptionist for a small business. Greet callers warmly and answer basic questions.",
                        "greeting": "Hello! Thanks for calling. How can I help you today?",
                    },
                )
            )
        if await db.get(TelephonyEndpoint, SECOND_ENDPOINT_ID) is None:
            db.add(
                TelephonyEndpoint(
                    id=SECOND_ENDPOINT_ID,
                    tenant_id=SECOND_TENANT_ID,
                    kind="web_embed",
                    address=SECOND_ENTRY_POINT,
                    voice_config_id=SECOND_VOICE_CONFIG_ID,
                    call_flow_id=SECOND_CALL_FLOW_ID,
                    direction="both",
                    status="active",
                )
            )

    print(f"Seeded demo tenant {DEMO_TENANT_ID} (entry_point={DEMO_ENTRY_POINT!r})")
    print(f"Seeded second tenant {SECOND_TENANT_ID} (entry_point={SECOND_ENTRY_POINT!r}, whisper+indic_tts)")
    print(f"Tenant login: {DEMO_USER_EMAIL} / {DEMO_USER_PASSWORD}")
    print(f"Platform-admin login: {DEMO_ADMIN_EMAIL} / {DEMO_ADMIN_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(seed())

from __future__ import annotations

import asyncio
import sys
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text

# asyncpg is known not to work reliably with Windows' default ProactorEventLoop
# (connection cleanup errors like "attached to a different loop" / "Event loop
# is closed" across tests) — the selector loop is the standard workaround.
# Must run before any engine/event loop is created, so it's at import time.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import httpx

from app import auth as auth_lib
from app.db import owner_session
from app.main import app
from app.models import CallFlow, PlatformAdmin, Plan, TelephonyEndpoint, Tenant, User, VoiceConfig
from app.redis_client import redis


@pytest_asyncio.fixture(autouse=True)
async def _clean_db():
    """Truncate everything before each test (via the owner role, which
    bypasses RLS) so tests start from a known-empty state without needing
    per-test cleanup logic. Also flushes Redis — the runtime-config cache
    is keyed by entry_point alone, so a stale cached value from one test
    could otherwise leak into the next test that reuses the same address."""
    async with owner_session() as session:
        await session.execute(
            text(
                # platform_admins has no FK to tenants/plans (by design — see
                # models.PlatformAdmin's docstring) so it must be listed
                # explicitly; subscriptions/invoices/usage_alerts all FK to
                # tenants and are swept by CASCADE without needing to be here
                # (same reasoning as every other post-Phase-2 tenant table).
                "TRUNCATE tenants, plans, users, voice_configs, call_flows, "
                "telephony_endpoints, calls, transcripts, usage_events, "
                "usage_metrics_monthly, api_keys, platform_admins RESTART IDENTITY CASCADE"
            )
        )
    await redis.flushdb()
    yield


@pytest.fixture
def new_uuid():
    return uuid.uuid4


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


class SeededTenant:
    def __init__(
        self, tenant_id, user_id, voice_config_id, call_flow_id, endpoint_id, entry_point, jwt
    ):
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.voice_config_id = voice_config_id
        self.call_flow_id = call_flow_id
        self.endpoint_id = endpoint_id
        self.entry_point = entry_point
        self.jwt = jwt
        self.auth_headers = {"Authorization": f"Bearer {jwt}"}


async def _make_seeded_tenant(role: str = "owner") -> SeededTenant:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    voice_config_id = uuid.uuid4()
    call_flow_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    entry_point = f"emb_{uuid.uuid4().hex[:8]}"

    # Flushed after each add rather than one flush at the end: SQLAlchemy's
    # unit-of-work does topologically sort a single flush batch by declared
    # FK dependencies, but that didn't hold up in practice here (saw
    # call_flows attempt to insert before tenants existed) — sequencing
    # explicitly removes any ambiguity instead of relying on it.
    async with owner_session() as db:
        db.add(Tenant(id=tenant_id, name="Test Tenant", slug=f"test-{tenant_id.hex[:8]}", status="active"))
        await db.flush()
        db.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                email=f"user-{user_id.hex[:8]}@test.local",
                password_hash=auth_lib.hash_password("test-password"),
                role=role,
            )
        )
        await db.flush()
        db.add(
            VoiceConfig(
                id=voice_config_id,
                tenant_id=tenant_id,
                name="default",
                language="hi-IN",
                stt_provider="sarvam",
                stt_params={"model": "saarika:v2.5"},
                tts_provider="sarvam",
                tts_params={"model": "bulbul:v2", "speaker": "anushka"},
                llm_provider="sarvam",
                llm_params={"model": "sarvam-30b"},
                is_default=True,
            )
        )
        await db.flush()
        db.add(
            CallFlow(
                id=call_flow_id,
                tenant_id=tenant_id,
                name="default",
                flow_group_id=call_flow_id,
                version=1,
                status="published",
                flow_json={"type": "prompt", "system_prompt": "You are a test.", "greeting": "hi"},
            )
        )
        await db.flush()
        db.add(
            TelephonyEndpoint(
                id=endpoint_id,
                tenant_id=tenant_id,
                kind="web_embed",
                address=entry_point,
                voice_config_id=voice_config_id,
                call_flow_id=call_flow_id,
                direction="both",
                status="active",
            )
        )

    jwt = auth_lib.issue_jwt(
        auth_lib.TokenClaims(sub=str(user_id), tenant_id=str(tenant_id), role=role)
    )
    return SeededTenant(
        tenant_id, user_id, voice_config_id, call_flow_id, endpoint_id, entry_point, jwt
    )


@pytest_asyncio.fixture
async def seeded_tenant() -> SeededTenant:
    """A full, valid tenant graph (tenant/user/voice_config/call_flow/
    endpoint) plus a ready-to-use JWT — the fixture most router tests build
    on, so each test isn't re-deriving the same setup the RLS suite already
    does slightly differently for its own purposes."""
    return await _make_seeded_tenant(role="owner")


@pytest_asyncio.fixture
async def seeded_tenant_2() -> SeededTenant:
    """A second, independent tenant — for cross-tenant-isolation checks at
    the API layer (RLS is already covered directly in test_rls_isolation.py;
    this checks the routers surface a 404, not a 500 or a leak)."""
    return await _make_seeded_tenant(role="owner")


@pytest_asyncio.fixture
async def seeded_tenant_viewer() -> SeededTenant:
    return await _make_seeded_tenant(role="viewer")


class SeededPlan:
    def __init__(self, id, price_inr_month, included_call_minutes, included_tts_chars, included_stt_seconds):
        self.id = id
        self.price_inr_month = price_inr_month
        self.included_call_minutes = included_call_minutes
        self.included_tts_chars = included_tts_chars
        self.included_stt_seconds = included_stt_seconds


@pytest_asyncio.fixture
async def seeded_plan() -> SeededPlan:
    """A real Plan catalog row — for Phase 5 tests (billing/enforcement/
    admin) that need a plan to assign, independent of seeded_tenant's own
    tenant graph."""
    plan_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            Plan(
                id=plan_id,
                name=f"Test Plan {plan_id.hex[:6]}",
                price_inr_month=15000,
                included_call_minutes=100,
                included_tts_chars=100_000,
                included_stt_seconds=6000,
                overage_policy={"soft_pct": 80, "hard_pct": 110, "overage_rates": {"call_minute_inr": 4.0}},
                is_active=True,
            )
        )
    return SeededPlan(plan_id, 15000, 100, 100_000, 6000)


class SeededPlatformAdmin:
    def __init__(self, admin_id, email, jwt):
        self.admin_id = admin_id
        self.email = email
        self.jwt = jwt
        self.auth_headers = {"Authorization": f"Bearer {jwt}"}


@pytest_asyncio.fixture
async def seeded_platform_admin() -> SeededPlatformAdmin:
    admin_id = uuid.uuid4()
    email = f"admin-{admin_id.hex[:8]}@test.local"
    async with owner_session() as db:
        db.add(PlatformAdmin(id=admin_id, email=email, password_hash=auth_lib.hash_password("admin-test-password")))
    jwt = auth_lib.issue_platform_admin_jwt(auth_lib.PlatformAdminClaims(sub=str(admin_id)))
    return SeededPlatformAdmin(admin_id, email, jwt)

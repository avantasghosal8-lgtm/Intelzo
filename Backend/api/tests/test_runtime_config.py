from __future__ import annotations

import uuid

import pytest

from app.redis_client import redis

pytestmark = pytest.mark.asyncio


async def test_resolves_a_known_entry_point(client, seeded_tenant):
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tenant_id"] == str(seeded_tenant.tenant_id)
    assert body["language"] == "hi-IN"
    assert body["stt"]["provider"] == "sarvam"
    assert body["tts"]["params"]["speaker"] == "anushka"
    assert body["flow"]["greeting"] == "hi"


async def test_404_for_unknown_entry_point(client, seeded_tenant):
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": "does-not-exist"},
    )
    assert resp.status_code == 404


async def test_404_when_tenant_id_does_not_match_the_endpoints_actual_tenant(client, seeded_tenant):
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(uuid.uuid4()), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 404


async def test_result_is_cached_in_redis(client, seeded_tenant):
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 200
    cached = await redis.get(f"rc:{seeded_tenant.entry_point}")
    assert cached is not None


async def test_workflow_flow_with_edges_survives_the_cache_round_trip(client, seeded_tenant):
    """FlowEdge's "from" field is aliased (Python keyword) — caching without
    by_alias wrote "from_", making every cache-HIT fetch of a workflow flow
    fail validation with a 500 (found live on real PSTN calls, 2026-07-13).
    The first fetch primes the cache; the second must serve from it."""
    from sqlalchemy import select

    from app.db import owner_session
    from app.models import CallFlow

    async with owner_session() as db:
        result = await db.execute(select(CallFlow).where(CallFlow.id == seeded_tenant.call_flow_id))
        flow = result.scalar_one()
        flow.flow_json = {
            "type": "workflow",
            "settings": {"persona_prompt": "You are a receptionist."},
            "variables": [{"name": "customer_name", "description": "Caller's name"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "Hi!"},
                {"id": "collect", "kind": "conversation", "objective": "Get the name.", "collect": ["customer_name"]},
                {"id": "end", "kind": "end", "closing": "Bye!", "outcome_tag": "done"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
        }
        await db.flush()
    await redis.delete(f"rc:{seeded_tenant.entry_point}")

    params = {"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point}
    first = await client.get("/runtime-config", params=params)
    assert first.status_code == 200
    second = await client.get("/runtime-config", params=params)  # cache hit
    assert second.status_code == 200
    assert second.json()["flow"]["edges"][0]["from"] == "start"


async def test_unreadable_cache_entry_heals_instead_of_500(client, seeded_tenant):
    await redis.set(f"rc:{seeded_tenant.entry_point}", '{"not": "a runtime config"}', ex=60)
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 200  # re-resolved and overwrote the bad entry


async def test_unpublished_flow_is_not_resolvable(client, seeded_tenant):
    from sqlalchemy import select

    from app.db import owner_session
    from app.models import CallFlow

    async with owner_session() as db:
        result = await db.execute(select(CallFlow).where(CallFlow.id == seeded_tenant.call_flow_id))
        flow = result.scalar_one()
        flow.status = "draft"

    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 404


# --- Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3/§4):
# plan-limit enforcement — checked on both the cache-miss and cache-hit
# paths, since the whole point is that a tenant can't outrun a hard-limit
# block just by hitting an already-cached entry_point. ---


async def _assign_plan(client, admin, tenant, plan) -> None:
    resp = await client.post(
        f"/admin/tenants/{tenant.tenant_id}/plan", headers=admin.auth_headers, json={"plan_id": str(plan.id)}
    )
    assert resp.status_code == 200


async def test_under_hard_limit_resolves_normally(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    await _assign_plan(client, seeded_platform_admin, seeded_tenant, seeded_plan)
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 200


async def test_over_hard_limit_returns_402(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    from app import usage_counters

    await _assign_plan(client, seeded_platform_admin, seeded_tenant, seeded_plan)
    # seeded_plan.included_call_minutes == 100, hard_pct == 110
    await usage_counters.incr(seeded_tenant.tenant_id, "call_minutes", 111)

    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 402


async def test_crossing_hard_limit_after_config_is_already_cached_still_blocks(
    client, seeded_platform_admin, seeded_tenant, seeded_plan
):
    from app import usage_counters

    await _assign_plan(client, seeded_platform_admin, seeded_tenant, seeded_plan)

    first = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert first.status_code == 200  # cached now

    await usage_counters.incr(seeded_tenant.tenant_id, "call_minutes", 111)

    second = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert second.status_code == 402, "cached RuntimeConfig must not bypass plan enforcement"


async def test_tenant_with_no_plan_is_unmetered(client, seeded_tenant):
    from app import usage_counters

    await usage_counters.incr(seeded_tenant.tenant_id, "call_minutes", 100_000)
    resp = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert resp.status_code == 200

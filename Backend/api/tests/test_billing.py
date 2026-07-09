from __future__ import annotations

import pytest

from app import usage_counters

pytestmark = pytest.mark.asyncio


async def test_get_plan_with_no_plan_assigned(client, seeded_tenant):
    resp = await client.get("/plan", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"] is None
    assert body["subscription_status"] is None
    assert body["call_minutes_pct"] is None
    assert body["over_hard_limit"] is False


async def test_get_plan_reflects_assigned_plan_and_usage(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    # seeded_plan.included_call_minutes == 100 — put the tenant at 50%
    await usage_counters.incr(seeded_tenant.tenant_id, "call_minutes", 50)

    resp = await client.get("/plan", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"]["id"] == str(seeded_plan.id)
    assert body["subscription_status"] == "active"
    assert body["call_minutes_used"] == 50.0
    assert body["call_minutes_pct"] == 50.0
    assert body["over_soft_limit"] is False
    assert body["over_hard_limit"] is False


async def test_get_plan_reports_over_soft_limit_once_crossed(
    client, seeded_platform_admin, seeded_tenant, seeded_plan
):
    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    await usage_counters.incr(seeded_tenant.tenant_id, "call_minutes", 85)  # 85% of 100

    resp = await client.get("/plan", headers=seeded_tenant.auth_headers)
    body = resp.json()
    assert body["over_soft_limit"] is True
    assert body["over_hard_limit"] is False


async def test_viewer_can_read_own_plan(client, seeded_tenant_viewer):
    resp = await client.get("/plan", headers=seeded_tenant_viewer.auth_headers)
    assert resp.status_code == 200


async def test_get_plan_requires_auth(client):
    resp = await client.get("/plan")
    assert resp.status_code in (401, 422)

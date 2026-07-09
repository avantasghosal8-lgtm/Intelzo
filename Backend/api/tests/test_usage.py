from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.asyncio


async def _seed_usage(seeded_tenant):
    from app.db import owner_session
    from app.models import Call, UsageEvent

    call_id = uuid.uuid4()
    now = datetime.now(UTC)
    async with owner_session() as db:
        db.add(
            Call(
                id=call_id,
                tenant_id=seeded_tenant.tenant_id,
                endpoint_id=seeded_tenant.endpoint_id,
                direction="inbound",
                started_at=now,
                answered_at=now,
                ended_at=now + timedelta(seconds=60),
                duration_seconds=60,
                status="completed",
            )
        )
        db.add(
            UsageEvent(
                tenant_id=seeded_tenant.tenant_id,
                call_id=call_id,
                provider="sarvam",
                metric="stt_seconds",
                quantity=60,
                occurred_at=now,
            )
        )
        db.add(
            UsageEvent(
                tenant_id=seeded_tenant.tenant_id,
                call_id=call_id,
                provider="sarvam",
                metric="tts_characters",
                quantity=200,
                occurred_at=now,
            )
        )
    return call_id


async def test_daily_series_reflects_seeded_usage(client, seeded_tenant):
    await _seed_usage(seeded_tenant)
    resp = await client.get("/usage/daily", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["points"]) == 1
    point = body["points"][0]
    assert point["calls_count"] == 1
    assert point["call_minutes"] == 1.0
    assert point["stt_seconds"] == 60.0
    assert point["tts_characters"] == 200.0


async def test_daily_export_csv(client, seeded_tenant):
    await _seed_usage(seeded_tenant)
    resp = await client.get("/usage/daily/export.csv", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    lines = resp.text.splitlines()
    assert lines[0] == "date,calls_count,call_minutes,stt_seconds,tts_characters,llm_tokens"
    assert len(lines) == 2  # header + one seeded day
    assert lines[1].split(",")[1] == "1"  # calls_count


async def test_daily_series_empty_range_returns_no_points(client, seeded_tenant):
    resp = await client.get(
        "/usage/daily",
        headers=seeded_tenant.auth_headers,
        params={
            "from": "2000-01-01T00:00:00Z",
            "to": "2000-01-02T00:00:00Z",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["points"] == []


async def test_summary_without_plan(client, seeded_tenant):
    await _seed_usage(seeded_tenant)
    resp = await client.get("/usage/summary", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["calls_today"] == 1
    assert body["plan"] is None
    assert body["plan_minutes_usage_pct"] is None
    assert body["success_rate_pct"] == 100.0


async def test_summary_with_plan_computes_usage_percentage(client, seeded_tenant):
    from app.db import owner_session
    from app.models import Plan, Tenant

    plan_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            Plan(
                id=plan_id,
                name="Standard",
                price_inr_month=15000,
                included_call_minutes=10,
                included_tts_chars=1_000_000,
                included_stt_seconds=100_000,
                overage_policy={},
            )
        )
        tenant = await db.get(Tenant, seeded_tenant.tenant_id)
        tenant.plan_id = plan_id

    await _seed_usage(seeded_tenant)  # 1 minute of calls
    resp = await client.get("/usage/summary", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"]["name"] == "Standard"
    assert body["plan_minutes_usage_pct"] == pytest.approx(10.0)  # 1 / 10 included minutes

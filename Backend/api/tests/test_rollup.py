from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.db import owner_session
from app.models import Call, UsageEvent, UsageMetricsMonthly
from app.rollup import rollup_usage_for_month
from app.settings import settings

pytestmark = pytest.mark.asyncio

SERVICE_HEADERS = {"X-Service-Token": settings.service_token}
# Calls/usage-events get server-assigned "now" timestamps, so the rollup
# month under test must track the real current month, not a hardcoded one.
MONTH = datetime.now(UTC).strftime("%Y-%m")


async def test_rollup_aggregates_usage_events_and_call_minutes(client, seeded_tenant):
    # Two completed calls this month, various usage events on each.
    call_ids = []
    for duration in (120, 180):  # seconds -> 2 + 3 = 5 minutes total
        start_resp = await client.post(
            "/internal/calls",
            headers=SERVICE_HEADERS,
            json={
                "tenant_id": str(seeded_tenant.tenant_id),
                "endpoint_id": str(seeded_tenant.endpoint_id),
                "direction": "inbound",
            },
        )
        call_id = start_resp.json()["call_id"]
        call_ids.append(call_id)

        async with owner_session() as db:
            call = await db.get(Call, call_id)
            call.duration_seconds = duration
            call.status = "completed"

        await client.post(
            "/internal/usage-events",
            headers=SERVICE_HEADERS,
            json={
                "tenant_id": str(seeded_tenant.tenant_id),
                "events": [
                    {
                        "tenant_id": str(seeded_tenant.tenant_id),
                        "call_id": call_id,
                        "provider": "sarvam_stt",
                        "metric": "stt_seconds",
                        "quantity": 10,
                        "occurred_at": datetime.now(UTC).isoformat(),
                    },
                    {
                        "tenant_id": str(seeded_tenant.tenant_id),
                        "call_id": call_id,
                        "provider": "sarvam_tts",
                        "metric": "tts_characters",
                        "quantity": 100,
                        "occurred_at": datetime.now(UTC).isoformat(),
                    },
                ],
            },
        )

    updated = await rollup_usage_for_month(MONTH)
    assert updated == 1

    async with owner_session() as db:
        row = await db.get(UsageMetricsMonthly, (seeded_tenant.tenant_id, MONTH))
        assert row.calls_count == 2
        assert float(row.call_minutes) == 5.0
        assert float(row.stt_seconds) == 20.0
        assert float(row.tts_characters) == 200.0


async def test_rollup_is_idempotent_and_updates_on_rerun(client, seeded_tenant):
    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
        },
    )
    call_id = start_resp.json()["call_id"]
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        call.duration_seconds = 60

    await rollup_usage_for_month(MONTH)

    # More usage arrives after the first rollup run (e.g. a late-arriving
    # batch) — re-running must update the existing row, not duplicate it.
    await client.post(
        "/internal/usage-events",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "events": [
                {
                    "tenant_id": str(seeded_tenant.tenant_id),
                    "call_id": call_id,
                    "provider": "sarvam_llm",
                    "metric": "llm_tokens",
                    "quantity": 500,
                    "occurred_at": datetime.now(UTC).isoformat(),
                }
            ],
        },
    )
    await rollup_usage_for_month(MONTH)

    async with owner_session() as db:
        from sqlalchemy import select

        rows = (
            (
                await db.execute(
                    select(UsageMetricsMonthly).where(
                        UsageMetricsMonthly.tenant_id == seeded_tenant.tenant_id,
                        UsageMetricsMonthly.month == MONTH,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1, "rollup created a duplicate row instead of upserting"
        assert float(rows[0].llm_tokens) == 500.0


async def test_on_demand_rollup_endpoint(client, seeded_tenant):
    resp = await client.post(f"/internal/rollup?month={MONTH}", headers=SERVICE_HEADERS)
    assert resp.status_code == 200
    assert "tenants_updated" in resp.json()


async def test_rollup_endpoint_requires_service_token(client):
    resp = await client.post(f"/internal/rollup?month={MONTH}")
    assert resp.status_code in (401, 422)

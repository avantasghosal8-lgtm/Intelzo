"""Phase 5 §6 task 7: the soft-alert (80%) dispatch fired from
routers/internal.py's usage-ingest paths, via app.billing.check_and_notify_usage_threshold.
Mocks WebhookAdapter.send the same way tests/test_connectors.py does — no
real network calls.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app import billing
from app.connector_adapters import RunResult, WebhookAdapter
from app.db import owner_session
from app.settings import settings

pytestmark = pytest.mark.asyncio

SERVICE_HEADERS = {"X-Service-Token": settings.service_token}


async def _setup(client, admin, tenant, plan):
    await client.post(
        f"/admin/tenants/{tenant.tenant_id}/plan", headers=admin.auth_headers, json={"plan_id": str(plan.id)}
    )
    connector_resp = await client.post(
        "/connectors",
        headers=tenant.auth_headers,
        json={"type": "webhook", "name": "Alerts", "config": {"url": "https://example.test/hook"}},
    )
    assert connector_resp.status_code == 201

    call_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(tenant.tenant_id), "endpoint_id": str(tenant.endpoint_id), "direction": "inbound"},
    )
    return call_resp.json()["call_id"]


async def test_crossing_soft_limit_dispatches_an_alert_through_a_connector(
    client, seeded_platform_admin, seeded_tenant, seeded_plan, monkeypatch
):
    calls: list[dict] = []

    async def fake_send(self, config, credentials, payload, *, operation=None):
        calls.append(payload)
        return RunResult(ok=True, response_summary={"status_code": 200})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    call_id = await _setup(client, seeded_platform_admin, seeded_tenant, seeded_plan)

    # seeded_plan.included_stt_seconds == 6000, soft_pct == 80 -> 80% == 4800
    resp = await client.post(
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
                    "quantity": 5000,
                    "occurred_at": datetime.now(UTC).isoformat(),
                }
            ],
        },
    )
    assert resp.status_code == 204
    assert len(calls) == 1
    assert calls[0]["event"] == "usage_alert"

    from sqlalchemy import select

    from app.models import ActionRun, UsageAlert

    async with owner_session() as db:
        alerts = (await db.execute(select(UsageAlert).where(UsageAlert.tenant_id == seeded_tenant.tenant_id))).scalars().all()
        assert len(alerts) == 1
        assert alerts[0].metric == "stt_seconds"
        assert alerts[0].threshold_pct == 80

        runs = (await db.execute(select(ActionRun).where(ActionRun.trigger == "usage_alert"))).scalars().all()
        assert len(runs) == 1
        assert runs[0].status == "sent"


async def test_a_second_crossing_the_same_month_does_not_alert_twice(
    client, seeded_platform_admin, seeded_tenant, seeded_plan, monkeypatch
):
    calls: list[dict] = []

    async def fake_send(self, config, credentials, payload, *, operation=None):
        calls.append(payload)
        return RunResult(ok=True, response_summary={"status_code": 200})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)
    call_id = await _setup(client, seeded_platform_admin, seeded_tenant, seeded_plan)

    for _ in range(2):
        resp = await client.post(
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
                        "quantity": 5000,
                        "occurred_at": datetime.now(UTC).isoformat(),
                    }
                ],
            },
        )
        assert resp.status_code == 204

    assert len(calls) == 1, "usage_alerts' unique constraint should dedupe the second crossing"


async def test_usage_events_retry_does_not_double_count_redis_counters(client, seeded_tenant):
    from app import usage_counters

    call_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "endpoint_id": str(seeded_tenant.endpoint_id), "direction": "inbound"},
    )
    call_id = call_resp.json()["call_id"]
    occurred_at = datetime.now(UTC).isoformat()
    payload = {
        "tenant_id": str(seeded_tenant.tenant_id),
        "events": [
            {
                "tenant_id": str(seeded_tenant.tenant_id),
                "call_id": call_id,
                "provider": "sarvam_tts",
                "metric": "tts_characters",
                "quantity": 100,
                "occurred_at": occurred_at,
            }
        ],
    }
    await client.post("/internal/usage-events", headers=SERVICE_HEADERS, json=payload)
    await client.post("/internal/usage-events", headers=SERVICE_HEADERS, json=payload)  # retried batch

    total = await usage_counters.get(seeded_tenant.tenant_id, "tts_characters")
    assert total == 100.0, "a retried usage-events batch must not double-count the Redis running counter"

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from app.settings import settings

pytestmark = pytest.mark.asyncio

SERVICE_HEADERS = {"X-Service-Token": settings.service_token}


def _workflow_flow_json(**overrides) -> dict:
    base = {
        "type": "workflow",
        "settings": {"persona_prompt": "x"},
        "variables": [
            {"name": "customer_name", "description": "Caller's name"},
            {"name": "skill_level", "type": "select", "options": ["beginner", "intermediate", "advanced"]},
        ],
        "nodes": [
            {"id": "start", "kind": "start", "greeting": "hi"},
            {"id": "collect", "kind": "conversation", "objective": "ask", "collect": ["customer_name"]},
            {"id": "end", "kind": "end", "closing": "bye"},
        ],
        "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
    }
    base.update(overrides)
    return base


async def _create_workflow_call_flow(client, tenant, **overrides) -> str:
    resp = await client.post(
        "/call-flows", headers=tenant.auth_headers, json={"name": "wf", "flow_json": _workflow_flow_json(**overrides)}
    )
    assert resp.status_code == 201
    return resp.json()["id"]


async def _start_call(client, tenant) -> str:
    resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(tenant.tenant_id), "endpoint_id": str(tenant.endpoint_id), "direction": "inbound"},
    )
    assert resp.status_code == 201
    return resp.json()["call_id"]


async def test_start_call_then_update_then_transcript_and_usage(client, seeded_tenant):
    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
            "livekit_room": "room-1",
        },
    )
    assert start_resp.status_code == 201
    call_id = start_resp.json()["call_id"]

    now = datetime.now(UTC).isoformat()
    update_resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "answered_at": now, "status": "active"},
    )
    assert update_resp.status_code == 204

    transcript_resp = await client.post(
        f"/internal/calls/{call_id}/transcript-batch",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "items": [{"seq": 1, "speaker": "agent", "text": "hi"}],
        },
    )
    assert transcript_resp.status_code == 204

    usage_resp = await client.post(
        "/internal/usage-events",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "events": [
                {
                    "tenant_id": str(seeded_tenant.tenant_id),
                    "call_id": call_id,
                    "provider": "sarvam_tts",
                    "metric": "tts_characters",
                    "quantity": 42,
                    "occurred_at": now,
                }
            ],
        },
    )
    assert usage_resp.status_code == 204

    # verify rows actually landed, via the owner role
    from sqlalchemy import select

    from app.db import owner_session
    from app.models import Call, Transcript, UsageEvent

    async with owner_session() as db:
        call = await db.get(Call, call_id)
        assert call.status == "active"
        assert call.answered_at is not None

        transcripts = (await db.execute(select(Transcript).where(Transcript.call_id == call_id))).scalars().all()
        assert len(transcripts) == 1 and transcripts[0].text == "hi"

        events = (await db.execute(select(UsageEvent).where(UsageEvent.call_id == call_id))).scalars().all()
        assert len(events) == 1 and float(events[0].quantity) == 42.0


async def test_usage_events_idempotent_on_retry(client, seeded_tenant):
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
    occurred_at = datetime.now(UTC).isoformat()
    payload = {
        "tenant_id": str(seeded_tenant.tenant_id),
        "events": [
            {
                "tenant_id": str(seeded_tenant.tenant_id),
                "call_id": call_id,
                "provider": "sarvam_stt",
                "metric": "stt_seconds",
                "quantity": 5,
                "occurred_at": occurred_at,
            }
        ],
    }

    # Same batch posted twice (simulating a retried fire-and-forget send)
    resp1 = await client.post("/internal/usage-events", headers=SERVICE_HEADERS, json=payload)
    resp2 = await client.post("/internal/usage-events", headers=SERVICE_HEADERS, json=payload)
    assert resp1.status_code == 204
    assert resp2.status_code == 204

    from sqlalchemy import select

    from app.db import owner_session
    from app.models import UsageEvent

    async with owner_session() as db:
        events = (await db.execute(select(UsageEvent).where(UsageEvent.call_id == call_id))).scalars().all()
        assert len(events) == 1, "duplicate usage event was inserted, idempotency broken"


async def test_internal_endpoints_reject_missing_service_token(client, seeded_tenant):
    resp = await client.post(
        "/internal/calls",
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
        },
    )
    assert resp.status_code in (401, 422)


async def test_ending_a_call_increments_the_call_minutes_redis_counter(client, seeded_tenant):
    from app import usage_counters

    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "endpoint_id": str(seeded_tenant.endpoint_id), "direction": "inbound"},
    )
    call_id = start_resp.json()["call_id"]
    answered = datetime.now(UTC)

    resp1 = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "answered_at": answered.isoformat()},
    )
    assert resp1.status_code == 204
    assert await usage_counters.get(seeded_tenant.tenant_id, "call_minutes") == 0.0, (
        "answered_at alone (no ended_at yet) must not increment the counter"
    )

    resp2 = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "ended_at": (answered + timedelta(seconds=120)).isoformat(),
            "status": "completed",
        },
    )
    assert resp2.status_code == 204
    assert await usage_counters.get(seeded_tenant.tenant_id, "call_minutes") == pytest.approx(2.0)


async def test_internal_endpoints_reject_wrong_service_token(client, seeded_tenant):
    resp = await client.post(
        "/internal/calls",
        headers={"X-Service-Token": "wrong-token"},
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
        },
    )
    assert resp.status_code == 401


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


async def test_internal_kb_search_finds_chunk_for_tenant(client, seeded_tenant):
    collection_resp = await client.post("/kb/collections", headers=seeded_tenant.auth_headers, json={"name": "FAQ"})
    collection_id = collection_resp.json()["id"]
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files={"file": ("hours.txt", io.BytesIO(b"The clinic is open Monday through Saturday."), "text/plain")},
    )

    resp = await client.post(
        "/internal/kb-search",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "query": "clinic open", "top_k": 5},
    )
    assert resp.status_code == 200
    snippets = resp.json()["snippets"]
    assert len(snippets) >= 1
    assert "Monday" in snippets[0]


async def test_internal_kb_search_scoped_to_tenant(client, seeded_tenant, seeded_tenant_2):
    collection_resp = await client.post(
        "/kb/collections", headers=seeded_tenant_2.auth_headers, json={"name": "Other"}
    )
    collection_id = collection_resp.json()["id"]
    await client.post(
        "/kb/documents",
        headers=seeded_tenant_2.auth_headers,
        data={"collection_id": collection_id},
        files={"file": ("x.txt", io.BytesIO(b"secret tenant two pricing information"), "text/plain")},
    )

    resp = await client.post(
        "/internal/kb-search",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "query": "secret pricing information"},
    )
    assert resp.status_code == 200
    assert resp.json()["snippets"] == []


@pytest.fixture(autouse=True)
def _fake_encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", Fernet.generate_key().decode())


async def _create_api_lookup_connector(client, tenant, **config_overrides) -> str:
    config = {"url": "https://pms.example.test/availability", "method": "GET", "auth_type": "none"}
    config.update(config_overrides)
    resp = await client.post(
        "/connectors", headers=tenant.auth_headers, json={"type": "api_lookup", "name": "PMS", "config": config}
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _mock_transport(handler):
    return httpx.MockTransport(handler)


async def test_internal_actions_lookup_success(client, seeded_tenant, monkeypatch):
    connector_id = await _create_api_lookup_connector(client, seeded_tenant)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"available": True})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_async_client(transport=_mock_transport(handler), **kw))

    resp = await client.post(
        "/internal/actions/lookup",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "connector_id": connector_id,
            "request": {"date": "2026-08-20"},
            "timeout_seconds": 3.0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["response"] == {"available": True}


async def test_internal_actions_lookup_timeout_returns_failure_not_500(client, seeded_tenant, monkeypatch):
    import asyncio

    connector_id = await _create_api_lookup_connector(client, seeded_tenant)

    async def slow_send(self, config, credentials, payload, *, operation=None):
        await asyncio.sleep(1)
        raise AssertionError("should have been cancelled by the timeout")

    from app.connector_adapters import ApiLookupAdapter

    monkeypatch.setattr(ApiLookupAdapter, "send", slow_send)

    resp = await client.post(
        "/internal/actions/lookup",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "connector_id": connector_id,
            "request": {},
            "timeout_seconds": 0.05,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "timed out" in body["error"]


async def test_internal_actions_lookup_rejects_non_api_lookup_connector(client, seeded_tenant):
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Hook", "config": {"url": "https://example.test/hook"}},
    )
    connector_id = resp.json()["id"]

    lookup_resp = await client.post(
        "/internal/actions/lookup",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "connector_id": connector_id, "request": {}},
    )
    assert lookup_resp.status_code == 404


async def test_internal_actions_dispatch_fires_webhook_and_records_action_run(client, seeded_tenant, monkeypatch):
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Hook", "config": {"url": "https://example.test/hook"}},
    )
    connector_id = resp.json()["id"]

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["called"] = True
        return httpx.Response(200, text="ok")

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_async_client(transport=_mock_transport(handler), **kw))

    call_id = await _start_call(client, seeded_tenant)
    dispatch_resp = await client.post(
        "/internal/actions/dispatch",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "connector_id": connector_id,
            "payload": {"event": "booked"},
            "call_id": call_id,
        },
    )
    assert dispatch_resp.status_code == 204
    assert captured.get("called") is True

    runs_resp = await client.get(
        "/action-runs", headers=seeded_tenant.auth_headers, params={"call_id": call_id}
    )
    runs = runs_resp.json()
    assert len(runs) == 1
    assert runs[0]["trigger"] == "in_call"
    assert runs[0]["status"] == "sent"


async def test_call_end_persists_captured_variables(client, seeded_tenant):
    call_flow_id = await _create_workflow_call_flow(client, seeded_tenant)
    call_id = await _start_call(client, seeded_tenant)

    resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "ended_at": datetime.now(UTC).isoformat(),
            "status": "completed",
            "call_flow_id": call_flow_id,
            "captured_variables": {"customer_name": "Arjun", "skill_level": "beginner"},
        },
    )
    assert resp.status_code == 204

    capture_resp = await client.get(f"/calls/{call_id}/capture", headers=seeded_tenant.auth_headers)
    assert capture_resp.status_code == 200
    body = capture_resp.json()
    assert body["data"] == {"customer_name": "Arjun", "skill_level": "beginner"}
    assert body["call_flow_id"] == call_flow_id
    assert any(v["name"] == "skill_level" for v in body["variable_defs"])


async def test_call_end_rejects_undeclared_captured_field(client, seeded_tenant):
    call_flow_id = await _create_workflow_call_flow(client, seeded_tenant)
    call_id = await _start_call(client, seeded_tenant)

    resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "status": "completed",
            "call_flow_id": call_flow_id,
            "captured_variables": {"not_a_declared_field": "x"},
        },
    )
    assert resp.status_code == 422


async def test_call_end_rejects_off_list_select_value(client, seeded_tenant):
    call_flow_id = await _create_workflow_call_flow(client, seeded_tenant)
    call_id = await _start_call(client, seeded_tenant)

    resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "status": "completed",
            "call_flow_id": call_flow_id,
            "captured_variables": {"skill_level": "expert"},
        },
    )
    assert resp.status_code == 422


async def test_captured_variables_are_available_to_automations(client, seeded_tenant, monkeypatch):
    connector_resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Hook", "config": {"url": "https://example.test/hook"}},
    )
    connector_id = connector_resp.json()["id"]
    await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "notify",
            "trigger_filter": {"status": "completed"},
            "connector_id": connector_id,
            "action_template": {"event": "booked", "message": "New booking from {{customer_name}}"},
        },
    )

    call_flow_id = await _create_workflow_call_flow(client, seeded_tenant)
    call_id = await _start_call(client, seeded_tenant)

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json as json_module

        captured["body"] = json_module.loads(request.content)
        return httpx.Response(200, text="ok")

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_async_client(transport=_mock_transport(handler), **kw))

    resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "ended_at": datetime.now(UTC).isoformat(),
            "status": "completed",
            "call_flow_id": call_flow_id,
            "captured_variables": {"customer_name": "Priya"},
        },
    )
    assert resp.status_code == 204
    assert "Priya" in captured["body"]["message"]


async def test_captures_csv_export_has_stable_columns(client, seeded_tenant):
    call_flow_id = await _create_workflow_call_flow(client, seeded_tenant)
    call_id = await _start_call(client, seeded_tenant)
    await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "status": "completed",
            "call_flow_id": call_flow_id,
            "captured_variables": {"customer_name": "Arjun", "skill_level": "beginner"},
        },
    )

    resp = await client.get(f"/call-flows/{call_flow_id}/captures/export.csv", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    text = resp.content.decode("utf-8-sig")
    header = text.splitlines()[0]
    assert header == "call_id,created_at,customer_name,skill_level"
    assert "Arjun" in text

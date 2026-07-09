"""Phase 4 (document/Phases/phase-4-telephony-and-sip.md): DID pool
assignment/release and outbound calls."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.db import owner_session
from app.models import Call, DidPool
from app.settings import settings

pytestmark = pytest.mark.asyncio

_RealAsyncClient = httpx.AsyncClient


def _patch_async_client(monkeypatch, handler):
    def factory(**kwargs):
        return _RealAsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


async def _add_pool_number(number: str, *, status: str = "available", tenant_id=None, cooling_off_until=None) -> None:
    async with owner_session() as db:
        db.add(
            DidPool(
                number=number,
                provider="plivo",
                status=status,
                assigned_tenant_id=tenant_id,
                cooling_off_until=cooling_off_until,
            )
        )


async def test_list_available_numbers_excludes_assigned(client, seeded_tenant):
    await _add_pool_number("+911100000001", status="available")
    await _add_pool_number("+911100000002", status="assigned", tenant_id=seeded_tenant.tenant_id)

    resp = await client.get("/did-pool/available", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    numbers = [r["number"] for r in resp.json()]
    assert "+911100000001" in numbers
    assert "+911100000002" not in numbers


async def test_list_available_numbers_reactivates_cooled_down_number(client, seeded_tenant):
    await _add_pool_number(
        "+911100000003",
        status="cooling_off",
        tenant_id=seeded_tenant.tenant_id,
        cooling_off_until=datetime.now(UTC) - timedelta(days=1),
    )

    resp = await client.get("/did-pool/available", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    numbers = [r["number"] for r in resp.json()]
    assert "+911100000003" in numbers


async def test_list_available_numbers_keeps_still_cooling_off_number_hidden(client, seeded_tenant):
    await _add_pool_number(
        "+911100000004",
        status="cooling_off",
        tenant_id=seeded_tenant.tenant_id,
        cooling_off_until=datetime.now(UTC) + timedelta(days=10),
    )

    resp = await client.get("/did-pool/available", headers=seeded_tenant.auth_headers)
    numbers = [r["number"] for r in resp.json()]
    assert "+911100000004" not in numbers


async def test_viewer_cannot_list_available_numbers(client, seeded_tenant_viewer):
    resp = await client.get("/did-pool/available", headers=seeded_tenant_viewer.auth_headers)
    assert resp.status_code == 403


async def test_assign_number_claims_it_for_the_tenant(client, seeded_tenant):
    await _add_pool_number("+911100000005")

    resp = await client.post("/did-pool/+911100000005/assign", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "assigned"
    assert body["assigned_tenant_id"] == str(seeded_tenant.tenant_id)

    mine = await client.get("/did-pool/mine", headers=seeded_tenant.auth_headers)
    assert "+911100000005" in [r["number"] for r in mine.json()]


async def test_assign_number_race_second_tenant_gets_409(client, seeded_tenant, seeded_tenant_2):
    await _add_pool_number("+911100000006")

    first = await client.post("/did-pool/+911100000006/assign", headers=seeded_tenant.auth_headers)
    assert first.status_code == 200

    second = await client.post("/did-pool/+911100000006/assign", headers=seeded_tenant_2.auth_headers)
    assert second.status_code == 409


async def test_assign_unknown_number_404s(client, seeded_tenant):
    resp = await client.post("/did-pool/+919999999999/assign", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_release_number_starts_cooling_off(client, seeded_tenant):
    await _add_pool_number("+911100000007", status="assigned", tenant_id=seeded_tenant.tenant_id)

    resp = await client.post("/did-pool/+911100000007/release", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204

    available = await client.get("/did-pool/available", headers=seeded_tenant.auth_headers)
    assert "+911100000007" not in [r["number"] for r in available.json()]


async def test_release_number_not_owned_404s(client, seeded_tenant, seeded_tenant_2):
    await _add_pool_number("+911100000008", status="assigned", tenant_id=seeded_tenant.tenant_id)

    resp = await client.post("/did-pool/+911100000008/release", headers=seeded_tenant_2.auth_headers)
    assert resp.status_code == 404


async def test_endpoint_creation_rejects_unassigned_pstn_number(client, seeded_tenant):
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "pstn_did",
            "address": "+911100000009",
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    assert resp.status_code == 422


async def _assign_and_create_pstn_endpoint(client, seeded_tenant, number: str) -> str:
    await _add_pool_number(number)
    assign = await client.post(f"/did-pool/{number}/assign", headers=seeded_tenant.auth_headers)
    assert assign.status_code == 200
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "pstn_did",
            "address": number,
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


async def test_endpoint_creation_succeeds_once_number_assigned(client, seeded_tenant):
    endpoint_id = await _assign_and_create_pstn_endpoint(client, seeded_tenant, "+911100000010")
    assert endpoint_id


async def test_outbound_call_501_when_plivo_not_configured(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "")
    monkeypatch.setattr(settings, "plivo_auth_token", "")
    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant.auth_headers,
        json={"endpoint_id": str(seeded_tenant.endpoint_id), "to_number": "+919000000000"},
    )
    assert resp.status_code == 501


async def test_outbound_call_success(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "MAXXXX")
    monkeypatch.setattr(settings, "plivo_auth_token", "tok")
    monkeypatch.setattr(settings, "telephony_gateway_base_url", "https://gateway.test")

    endpoint_id = await _assign_and_create_pstn_endpoint(client, seeded_tenant, "+911100000011")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"request_uuid": "req-1", "api_id": "api-1"})

    _patch_async_client(monkeypatch, handler)

    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant.auth_headers,
        json={"endpoint_id": endpoint_id, "to_number": "+919000000000"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "ringing"
    assert body["callee_id"] == "+919000000000"

    fetched = await client.get(f"/outbound-calls/{body['id']}", headers=seeded_tenant.auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "ringing"


async def test_outbound_call_marks_failed_when_plivo_errors(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "MAXXXX")
    monkeypatch.setattr(settings, "plivo_auth_token", "tok")
    monkeypatch.setattr(settings, "telephony_gateway_base_url", "https://gateway.test")

    endpoint_id = await _assign_and_create_pstn_endpoint(client, seeded_tenant, "+911100000012")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad request")

    _patch_async_client(monkeypatch, handler)

    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant.auth_headers,
        json={"endpoint_id": endpoint_id, "to_number": "+919000000000"},
    )
    assert resp.status_code == 201
    assert resp.json()["status"] == "failed"


async def test_outbound_call_requires_pstn_did_endpoint(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "MAXXXX")
    monkeypatch.setattr(settings, "plivo_auth_token", "tok")
    monkeypatch.setattr(settings, "telephony_gateway_base_url", "https://gateway.test")

    # seeded_tenant's default endpoint is web_embed, not pstn_did.
    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant.auth_headers,
        json={"endpoint_id": str(seeded_tenant.endpoint_id), "to_number": "+919000000000"},
    )
    assert resp.status_code == 422


async def test_outbound_call_concurrent_cap(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "MAXXXX")
    monkeypatch.setattr(settings, "plivo_auth_token", "tok")
    monkeypatch.setattr(settings, "telephony_gateway_base_url", "https://gateway.test")
    monkeypatch.setattr(settings, "max_concurrent_outbound_calls_per_tenant", 1)

    endpoint_id = await _assign_and_create_pstn_endpoint(client, seeded_tenant, "+911100000013")

    async with owner_session() as db:
        db.add(
            Call(
                id=uuid.uuid4(),
                tenant_id=seeded_tenant.tenant_id,
                endpoint_id=uuid.UUID(endpoint_id),
                direction="outbound",
                status="ringing",
            )
        )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"request_uuid": "req-1"})

    _patch_async_client(monkeypatch, handler)

    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant.auth_headers,
        json={"endpoint_id": endpoint_id, "to_number": "+919000000000"},
    )
    assert resp.status_code == 429


async def test_outbound_call_cross_tenant_endpoint_404s(client, seeded_tenant, seeded_tenant_2, monkeypatch):
    monkeypatch.setattr(settings, "plivo_auth_id", "MAXXXX")
    monkeypatch.setattr(settings, "plivo_auth_token", "tok")
    monkeypatch.setattr(settings, "telephony_gateway_base_url", "https://gateway.test")

    resp = await client.post(
        "/outbound-calls",
        headers=seeded_tenant_2.auth_headers,
        json={"endpoint_id": str(seeded_tenant.endpoint_id), "to_number": "+919000000000"},
    )
    assert resp.status_code == 404

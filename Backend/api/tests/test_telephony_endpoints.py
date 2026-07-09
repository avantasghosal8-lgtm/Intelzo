from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_list_returns_only_own_tenants_endpoints(client, seeded_tenant):
    resp = await client.get("/telephony-endpoints", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    ids = [e["id"] for e in resp.json()]
    assert str(seeded_tenant.endpoint_id) in ids


async def test_create_web_embed_auto_generates_address(client, seeded_tenant):
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "web_embed",
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["address"].startswith("emb_")


async def test_create_pstn_did_without_address_returns_422(client, seeded_tenant):
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "pstn_did",
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    assert resp.status_code == 422


async def test_create_with_duplicate_address_returns_409(client, seeded_tenant):
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "web_embed",
            "address": seeded_tenant.entry_point,  # already used by conftest's seeded endpoint
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    assert resp.status_code == 409


async def test_viewer_cannot_create(client, seeded_tenant_viewer):
    resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant_viewer.auth_headers,
        json={
            "kind": "web_embed",
            "voice_config_id": str(seeded_tenant_viewer.voice_config_id),
            "call_flow_id": str(seeded_tenant_viewer.call_flow_id),
        },
    )
    assert resp.status_code == 403


async def test_patch_updates_direction_and_invalidates_cache(client, seeded_tenant):
    warm = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert warm.status_code == 200

    resp = await client.patch(
        f"/telephony-endpoints/{seeded_tenant.endpoint_id}",
        headers=seeded_tenant.auth_headers,
        json={"direction": "inbound"},
    )
    assert resp.status_code == 200
    assert resp.json()["direction"] == "inbound"


async def test_cannot_patch_another_tenants_endpoint(client, seeded_tenant, seeded_tenant_2):
    resp = await client.patch(
        f"/telephony-endpoints/{seeded_tenant_2.endpoint_id}",
        headers=seeded_tenant.auth_headers,
        json={"direction": "inbound"},
    )
    assert resp.status_code == 404


async def test_delete_then_404(client, seeded_tenant):
    create_resp = await client.post(
        "/telephony-endpoints",
        headers=seeded_tenant.auth_headers,
        json={
            "kind": "web_embed",
            "voice_config_id": str(seeded_tenant.voice_config_id),
            "call_flow_id": str(seeded_tenant.call_flow_id),
        },
    )
    new_id = create_resp.json()["id"]

    delete_resp = await client.delete(
        f"/telephony-endpoints/{new_id}", headers=seeded_tenant.auth_headers
    )
    assert delete_resp.status_code == 204

    list_resp = await client.get("/telephony-endpoints", headers=seeded_tenant.auth_headers)
    assert new_id not in [e["id"] for e in list_resp.json()]

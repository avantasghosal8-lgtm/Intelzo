from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_create_returns_plaintext_once(client, seeded_tenant):
    resp = await client.post(
        "/api-keys", headers=seeded_tenant.auth_headers, json={"name": "CI key", "scopes": []}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["key"].startswith("intz_")
    assert body["key_preview"] == body["key"][-4:]


async def test_list_masks_key(client, seeded_tenant):
    create_resp = await client.post(
        "/api-keys", headers=seeded_tenant.auth_headers, json={"name": "CI key", "scopes": []}
    )
    plaintext = create_resp.json()["key"]

    list_resp = await client.get("/api-keys", headers=seeded_tenant.auth_headers)
    assert list_resp.status_code == 200
    body = list_resp.json()[0]
    assert "key" not in body
    assert body["key_preview"] == plaintext[-4:]


async def test_revoke_sets_revoked_at_not_hard_delete(client, seeded_tenant):
    create_resp = await client.post(
        "/api-keys", headers=seeded_tenant.auth_headers, json={"name": "CI key", "scopes": []}
    )
    key_id = create_resp.json()["id"]

    revoke_resp = await client.delete(f"/api-keys/{key_id}", headers=seeded_tenant.auth_headers)
    assert revoke_resp.status_code == 204

    list_resp = await client.get("/api-keys", headers=seeded_tenant.auth_headers)
    entries = [k for k in list_resp.json() if k["id"] == key_id]
    assert len(entries) == 1
    assert entries[0]["revoked_at"] is not None


async def test_viewer_cannot_create(client, seeded_tenant_viewer):
    resp = await client.post(
        "/api-keys", headers=seeded_tenant_viewer.auth_headers, json={"name": "x", "scopes": []}
    )
    assert resp.status_code == 403


async def test_cannot_revoke_another_tenants_key(client, seeded_tenant, seeded_tenant_2):
    create_resp = await client.post(
        "/api-keys", headers=seeded_tenant_2.auth_headers, json={"name": "CI key", "scopes": []}
    )
    key_id = create_resp.json()["id"]

    resp = await client.delete(f"/api-keys/{key_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404

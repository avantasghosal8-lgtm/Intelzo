from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_get_tenant(client, seeded_tenant):
    resp = await client.get("/tenant", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == str(seeded_tenant.tenant_id)
    assert resp.json()["embed_allowed_origins"] == []


async def test_viewer_cannot_patch(client, seeded_tenant_viewer):
    resp = await client.patch(
        "/tenant", headers=seeded_tenant_viewer.auth_headers, json={"name": "New Name"}
    )
    assert resp.status_code == 403


async def test_owner_can_patch_name_and_allowlist(client, seeded_tenant):
    resp = await client.patch(
        "/tenant",
        headers=seeded_tenant.auth_headers,
        json={"name": "Renamed Clinic", "embed_allowed_origins": ["https://example.com"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Renamed Clinic"
    assert body["embed_allowed_origins"] == ["https://example.com"]


async def test_cannot_see_another_tenant(client, seeded_tenant, seeded_tenant_2):
    resp = await client.get("/tenant", headers=seeded_tenant.auth_headers)
    assert resp.json()["id"] != str(seeded_tenant_2.tenant_id)

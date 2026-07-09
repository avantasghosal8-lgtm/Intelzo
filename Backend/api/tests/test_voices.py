from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_list_all_voices(client, seeded_tenant):
    resp = await client.get("/voices", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    ids = [v["id"] for v in resp.json()]
    assert "anushka" in ids
    assert "hi_IN-pratham-medium" in ids


async def test_filter_by_provider(client, seeded_tenant):
    resp = await client.get("/voices", headers=seeded_tenant.auth_headers, params={"provider": "sarvam"})
    assert resp.status_code == 200
    body = resp.json()
    assert all(v["id"] == "anushka" for v in body)
    assert len(body) == 1


async def test_whisper_has_no_voices(client, seeded_tenant):
    resp = await client.get("/voices", headers=seeded_tenant.auth_headers, params={"provider": "whisper"})
    assert resp.status_code == 200
    assert resp.json() == []


async def test_unknown_provider_returns_empty_list(client, seeded_tenant):
    resp = await client.get(
        "/voices", headers=seeded_tenant.auth_headers, params={"provider": "nonexistent"}
    )
    assert resp.status_code == 200
    assert resp.json() == []

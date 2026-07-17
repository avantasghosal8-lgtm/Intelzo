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


# -- holidays (2026-07-17) ---------------------------------------------------


async def test_holidays_roundtrip(client, seeded_tenant):
    resp = await client.patch(
        "/tenant",
        headers=seeded_tenant.auth_headers,
        json={"holidays": {"weekly": ["sat", "sun"], "dates": ["2026-08-15"]}},
    )
    assert resp.status_code == 200
    assert resp.json()["holidays"] == {"weekly": ["sat", "sun"], "dates": ["2026-08-15"]}

    resp = await client.get("/tenant", headers=seeded_tenant.auth_headers)
    assert resp.json()["holidays"]["weekly"] == ["sat", "sun"]


async def test_holidays_rejects_bad_weekday_and_bad_date(client, seeded_tenant):
    resp = await client.patch(
        "/tenant", headers=seeded_tenant.auth_headers, json={"holidays": {"weekly": ["saturday"]}}
    )
    assert resp.status_code == 422
    resp = await client.patch(
        "/tenant", headers=seeded_tenant.auth_headers, json={"holidays": {"dates": ["15-08-2026"]}}
    )
    assert resp.status_code == 422


async def test_holiday_notice_reaches_runtime_config_and_cache_is_invalidated(client, seeded_tenant):
    params = {"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point}
    # Prime the cache with the no-holidays config.
    first = await client.get("/runtime-config", params=params)
    assert first.status_code == 200
    assert "HOLIDAYS" not in first.json()["flow"]["system_prompt"]

    resp = await client.patch(
        "/tenant",
        headers=seeded_tenant.auth_headers,
        json={"holidays": {"weekly": ["sun"], "dates": ["2026-08-15"]}},
    )
    assert resp.status_code == 200

    # Immediately after the PATCH — a stale cache would still say no holidays.
    second = await client.get("/runtime-config", params=params)
    prompt = second.json()["flow"]["system_prompt"]
    assert "HOLIDAYS" in prompt
    assert "Sunday" in prompt
    assert "2026-08-15" in prompt
    # No-holidays tenants keep a byte-identical prompt (no stray notice).
    resp = await client.patch(
        "/tenant", headers=seeded_tenant.auth_headers, json={"holidays": {"weekly": [], "dates": []}}
    )
    third = await client.get("/runtime-config", params=params)
    assert third.json()["flow"]["system_prompt"] == first.json()["flow"]["system_prompt"]

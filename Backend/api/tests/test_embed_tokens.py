from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def _set_allowlist(seeded_tenant, origins):
    from app.db import owner_session
    from app.models import Tenant

    async with owner_session() as db:
        tenant = await db.get(Tenant, seeded_tenant.tenant_id)
        tenant.embed_allowed_origins = origins


async def test_501_when_livekit_not_configured(client, seeded_tenant):
    await _set_allowlist(seeded_tenant, ["https://example.com"])
    resp = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://example.com"},
    )
    assert resp.status_code == 501


async def test_403_for_unknown_embed_key(client, seeded_tenant):
    resp = await client.post(
        "/embed-tokens", json={"embed_key": "emb_does_not_exist"}, headers={"Origin": "https://example.com"}
    )
    assert resp.status_code == 403


async def test_403_when_allowlist_empty(client, seeded_tenant):
    # conftest's seeded tenant starts with an empty embed_allowed_origins —
    # safe-by-default, deny everything until explicitly configured.
    resp = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://example.com"},
    )
    assert resp.status_code == 403


async def test_403_when_origin_not_in_allowlist(client, seeded_tenant):
    await _set_allowlist(seeded_tenant, ["https://allowed.example.com"])
    resp = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://not-allowed.example.com"},
    )
    assert resp.status_code == 403


async def test_mints_token_when_livekit_configured(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "livekit_url", "ws://localhost:7880")
    monkeypatch.setattr(settings, "livekit_api_key", "test-key")
    monkeypatch.setattr(settings, "livekit_api_secret", "test-secret")
    await _set_allowlist(seeded_tenant, ["https://example.com"])

    resp = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://example.com"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["livekit_url"] == "ws://localhost:7880"
    assert body["token"]
    assert str(seeded_tenant.tenant_id) in body["room"]


async def test_rate_limit_exceeded_returns_429(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "embed_rate_limit_per_minute", 1)
    await _set_allowlist(seeded_tenant, ["https://example.com"])

    first = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://example.com"},
    )
    assert first.status_code == 501  # livekit not configured, but under the rate limit

    second = await client.post(
        "/embed-tokens",
        json={"embed_key": seeded_tenant.entry_point},
        headers={"Origin": "https://example.com"},
    )
    assert second.status_code == 429


async def test_test_agent_token_requires_admin_role(client, seeded_tenant_viewer):
    resp = await client.post(
        "/test-agent-token",
        params={"endpoint_id": str(seeded_tenant_viewer.endpoint_id)},
        headers=seeded_tenant_viewer.auth_headers,
    )
    assert resp.status_code == 403


async def test_test_agent_token_rejects_another_tenants_endpoint(client, seeded_tenant, seeded_tenant_2):
    resp = await client.post(
        "/test-agent-token",
        params={"endpoint_id": str(seeded_tenant_2.endpoint_id)},
        headers=seeded_tenant.auth_headers,
    )
    assert resp.status_code == 404


async def test_test_agent_token_501_when_livekit_not_configured(client, seeded_tenant):
    resp = await client.post(
        "/test-agent-token",
        params={"endpoint_id": str(seeded_tenant.endpoint_id)},
        headers=seeded_tenant.auth_headers,
    )
    assert resp.status_code == 501

from __future__ import annotations

import pytest

from app.settings import settings

pytestmark = pytest.mark.asyncio


async def test_login_succeeds_with_correct_credentials(client, seeded_tenant):
    # seeded_tenant's user was created with a known password via
    # auth_lib.hash_password directly (not through the login endpoint), so
    # log in against that same password.
    resp = await client.post(
        "/auth/login",
        json={"email": (await _user_email(seeded_tenant)), "password": "test-password"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


async def test_login_fails_with_wrong_password(client, seeded_tenant):
    resp = await client.post(
        "/auth/login",
        json={"email": (await _user_email(seeded_tenant)), "password": "wrong-password"},
    )
    assert resp.status_code == 401


async def test_login_fails_for_unknown_email(client):
    resp = await client.post(
        "/auth/login", json={"email": "nobody@nowhere.test", "password": "x"}
    )
    assert resp.status_code == 401


async def test_me_returns_claims_from_valid_token(client, seeded_tenant):
    resp = await client.get("/me", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["tenant_id"] == str(seeded_tenant.tenant_id)
    assert body["role"] == "owner"
    # Portal-shell fields (Phase 3.1): email + tenant name ride along.
    assert body["email"] == await _user_email(seeded_tenant)
    assert body["tenant_name"]


async def test_me_rejects_missing_auth_header(client):
    resp = await client.get("/me")
    assert resp.status_code in (401, 422)


async def test_me_rejects_garbage_token(client):
    resp = await client.get("/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert resp.status_code == 401


async def test_login_is_rate_limited_per_minute(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 2)
    for _ in range(2):
        resp = await client.post(
            "/auth/login", json={"email": "nobody@nowhere.test", "password": "x"}
        )
        assert resp.status_code == 401  # under the limit, just a normal bad-credentials response

    resp = await client.post(
        "/auth/login", json={"email": "nobody@nowhere.test", "password": "x"}
    )
    assert resp.status_code == 429


async def _user_email(seeded_tenant) -> str:
    from sqlalchemy import select

    from app.db import owner_session
    from app.models import User

    async with owner_session() as db:
        result = await db.execute(select(User).where(User.id == seeded_tenant.user_id))
        return result.scalar_one().email

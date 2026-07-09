from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_admin_login_succeeds_with_correct_credentials(client, seeded_platform_admin):
    resp = await client.post(
        "/admin/auth/login", json={"email": seeded_platform_admin.email, "password": "admin-test-password"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"]


async def test_admin_login_rejects_wrong_password(client, seeded_platform_admin):
    resp = await client.post(
        "/admin/auth/login", json={"email": seeded_platform_admin.email, "password": "wrong-password"}
    )
    assert resp.status_code == 401


async def test_admin_login_rejects_unknown_email(client):
    resp = await client.post("/admin/auth/login", json={"email": "nobody@test.local", "password": "x"})
    assert resp.status_code == 401


async def test_admin_me_returns_the_admin(client, seeded_platform_admin):
    resp = await client.get("/admin/me", headers=seeded_platform_admin.auth_headers)
    assert resp.status_code == 200
    assert resp.json()["email"] == seeded_platform_admin.email


async def test_admin_me_rejects_a_regular_tenant_jwt(client, seeded_tenant):
    resp = await client.get("/admin/me", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 401


async def test_a_platform_admin_token_cannot_be_used_as_a_tenant_jwt(client, seeded_platform_admin):
    resp = await client.get("/me", headers=seeded_platform_admin.auth_headers)
    assert resp.status_code == 401

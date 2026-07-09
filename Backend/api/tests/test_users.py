from __future__ import annotations

import pytest

from conftest import _make_seeded_tenant

pytestmark = pytest.mark.asyncio


async def test_admin_cannot_list_users(client, seeded_tenant):
    admin = await _make_seeded_tenant(role="admin")
    resp = await client.get("/users", headers=admin.auth_headers)
    # Roles table (phase-3 doc §3): "admin: all but billing/users" — this
    # whole router is owner-only.
    assert resp.status_code == 403


async def test_owner_can_list_and_create_user(client, seeded_tenant):
    list_resp = await client.get("/users", headers=seeded_tenant.auth_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    create_resp = await client.post(
        "/users",
        headers=seeded_tenant.auth_headers,
        json={"email": "new-viewer@test.local", "password": "temp-pass-123", "role": "viewer"},
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["role"] == "viewer"

    login_resp = await client.post(
        "/auth/login", json={"email": "new-viewer@test.local", "password": "temp-pass-123"}
    )
    assert login_resp.status_code == 200


async def test_create_duplicate_email_returns_409(client, seeded_tenant):
    from app.db import owner_session
    from app.models import User

    async with owner_session() as db:
        existing = await db.get(User, seeded_tenant.user_id)
        existing_email = existing.email

    resp = await client.post(
        "/users",
        headers=seeded_tenant.auth_headers,
        json={"email": existing_email, "password": "whatever123", "role": "viewer"},
    )
    assert resp.status_code == 409


async def test_delete_self_returns_409(client, seeded_tenant):
    resp = await client.delete(f"/users/{seeded_tenant.user_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 409


async def test_delete_last_owner_returns_409(client, seeded_tenant):
    viewer_create = await client.post(
        "/users",
        headers=seeded_tenant.auth_headers,
        json={"email": "viewer2@test.local", "password": "temp-pass-123", "role": "viewer"},
    )
    viewer_id = viewer_create.json()["id"]

    # seeded_tenant's own user is the tenant's only owner — deleting some
    # *other* user is fine, but demoting/deleting the sole owner must not be
    # allowed via either route.
    delete_other = await client.delete(f"/users/{viewer_id}", headers=seeded_tenant.auth_headers)
    assert delete_other.status_code == 204

    # Make a second account, then promote it isn't needed — directly assert
    # against the sole existing owner via a fresh second-tenant scenario
    # would conflate tenants, so instead try demoting the only owner's role.
    demote_resp = await client.patch(
        f"/users/{seeded_tenant.user_id}", headers=seeded_tenant.auth_headers, json={"role": "admin"}
    )
    assert demote_resp.status_code == 409


async def test_last_owner_check_allows_deleting_owner_when_a_second_owner_exists(client, seeded_tenant):
    second_owner = await client.post(
        "/users",
        headers=seeded_tenant.auth_headers,
        json={"email": "owner2@test.local", "password": "temp-pass-123", "role": "owner"},
    )
    second_owner_id = second_owner.json()["id"]

    resp = await client.delete(f"/users/{second_owner_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204

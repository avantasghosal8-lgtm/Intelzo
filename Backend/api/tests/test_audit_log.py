from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.settings import settings

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _fake_encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", Fernet.generate_key().decode())


async def test_api_key_creation_is_audited(client, seeded_tenant):
    resp = await client.post(
        "/api-keys", headers=seeded_tenant.auth_headers, json={"name": "CI key", "scopes": []}
    )
    assert resp.status_code == 201

    log_resp = await client.get("/audit-log", headers=seeded_tenant.auth_headers)
    assert log_resp.status_code == 200
    entries = log_resp.json()
    assert any(e["action"] == "api_key.created" for e in entries)


async def test_connector_credential_update_is_audited(client, seeded_tenant):
    create_resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "test hook", "config": {"url": "https://example.com"}},
    )
    assert create_resp.status_code == 201
    connector_id = create_resp.json()["id"]

    update_resp = await client.patch(
        f"/connectors/{connector_id}",
        headers=seeded_tenant.auth_headers,
        json={
            "type": "webhook",
            "name": "test hook",
            "config": {"url": "https://example.com"},
            "credentials": {"secret": "s3cr3t"},
        },
    )
    assert update_resp.status_code == 200

    log_resp = await client.get("/audit-log", headers=seeded_tenant.auth_headers)
    actions = [e["action"] for e in log_resp.json()]
    assert "connector.created" in actions
    assert "connector.credentials_updated" in actions


async def test_audit_log_entry_never_contains_raw_credentials(client, seeded_tenant):
    await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={
            "type": "webhook",
            "name": "test hook",
            "config": {"url": "https://example.com"},
            "credentials": {"secret": "s3cr3t-value"},
        },
    )
    log_resp = await client.get("/audit-log", headers=seeded_tenant.auth_headers)
    body = log_resp.json()
    assert "s3cr3t-value" not in str(body)


async def test_viewer_cannot_read_audit_log(client, seeded_tenant_viewer):
    resp = await client.get("/audit-log", headers=seeded_tenant_viewer.auth_headers)
    assert resp.status_code == 403


async def test_tenant_only_sees_its_own_audit_log(client, seeded_tenant, seeded_tenant_2):
    await client.post(
        "/api-keys", headers=seeded_tenant.auth_headers, json={"name": "tenant-1 key", "scopes": []}
    )
    resp = await client.get("/audit-log", headers=seeded_tenant_2.auth_headers)
    assert resp.status_code == 200
    assert resp.json() == []


async def test_user_role_change_is_audited(client, seeded_tenant):
    create_resp = await client.post(
        "/users",
        headers=seeded_tenant.auth_headers,
        json={"email": "teammate@test.local", "password": "temp-pass-123", "role": "viewer"},
    )
    assert create_resp.status_code == 201
    user_id = create_resp.json()["id"]

    update_resp = await client.patch(
        f"/users/{user_id}", headers=seeded_tenant.auth_headers, json={"role": "admin"}
    )
    assert update_resp.status_code == 200

    log_resp = await client.get("/audit-log", headers=seeded_tenant.auth_headers)
    entries = [e for e in log_resp.json() if e["action"] == "user.role_changed"]
    assert len(entries) == 1
    assert entries[0]["metadata"] == {"old_role": "viewer", "new_role": "admin"}

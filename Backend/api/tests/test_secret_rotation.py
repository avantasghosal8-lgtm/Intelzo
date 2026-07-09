from __future__ import annotations

import pytest

from app import auth as auth_lib
from app.settings import settings

pytestmark = pytest.mark.asyncio


async def test_jwt_signed_under_previous_secret_still_validates(client, seeded_tenant, monkeypatch):
    old_secret = settings.jwt_secret
    old_token = auth_lib.issue_jwt(
        auth_lib.TokenClaims(sub=seeded_tenant.user_id.hex, tenant_id=str(seeded_tenant.tenant_id), role="owner")
    )

    monkeypatch.setattr(settings, "jwt_secret", "a-brand-new-rotated-secret")
    monkeypatch.setattr(settings, "jwt_secret_previous", old_secret)

    resp = await client.get("/me", headers={"Authorization": f"Bearer {old_token}"})
    assert resp.status_code == 200


async def test_jwt_signed_under_old_secret_rejected_once_previous_is_cleared(client, seeded_tenant, monkeypatch):
    old_secret = settings.jwt_secret
    old_token = auth_lib.issue_jwt(
        auth_lib.TokenClaims(sub=seeded_tenant.user_id.hex, tenant_id=str(seeded_tenant.tenant_id), role="owner")
    )

    monkeypatch.setattr(settings, "jwt_secret", "a-brand-new-rotated-secret")
    monkeypatch.setattr(settings, "jwt_secret_previous", "")  # rotation window closed
    assert old_secret != "a-brand-new-rotated-secret"

    resp = await client.get("/me", headers={"Authorization": f"Bearer {old_token}"})
    assert resp.status_code == 401


async def test_new_tokens_are_signed_with_the_current_secret_only(seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "current-secret")
    monkeypatch.setattr(settings, "jwt_secret_previous", "stale-previous-secret")
    token = auth_lib.issue_jwt(
        auth_lib.TokenClaims(sub=seeded_tenant.user_id.hex, tenant_id=str(seeded_tenant.tenant_id), role="owner")
    )
    # Decodes fine under the current secret directly — never signed with previous.
    import jwt as pyjwt

    pyjwt.decode(token, "current-secret", algorithms=[settings.jwt_algorithm])
    with pytest.raises(pyjwt.PyJWTError):
        pyjwt.decode(token, "stale-previous-secret", algorithms=[settings.jwt_algorithm])


async def test_service_token_rotation_accepts_both_during_the_window(client, seeded_tenant, monkeypatch):
    old_token = settings.service_token
    monkeypatch.setattr(settings, "service_token", "a-brand-new-rotated-service-token")
    monkeypatch.setattr(settings, "service_token_previous", old_token)

    resp = await client.post(
        "/internal/calls",
        headers={"X-Service-Token": old_token},
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
            "livekit_room": "room-rotation-test",
        },
    )
    assert resp.status_code == 201


async def test_service_token_rejected_once_previous_is_cleared(client, monkeypatch):
    monkeypatch.setattr(settings, "service_token", "a-brand-new-rotated-service-token")
    monkeypatch.setattr(settings, "service_token_previous", "")

    resp = await client.post(
        "/internal/calls",
        headers={"X-Service-Token": "dev-only-service-token-change-in-production"},
        json={"tenant_id": "00000000-0000-0000-0000-000000000000", "endpoint_id": "00000000-0000-0000-0000-000000000000", "direction": "inbound"},
    )
    assert resp.status_code == 401

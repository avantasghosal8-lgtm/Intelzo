"""API key inventory/management (document/Phases/phase-3-portal-and-embed.md
§3: "/settings ... API keys"). Nothing in this codebase authenticates via
these yet — this phase only builds CRUD for tenants to generate/revoke keys
they can use with future integrations, matching the doc's stated scope.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..audit import record_audit_event
from ..models import ApiKey
from ..schemas import ApiKeyCreatedOut, ApiKeyCreateIn, ApiKeyOut

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


@router.get("", response_model=list[ApiKeyOut])
async def list_api_keys(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[ApiKeyOut]:
    result = await db.execute(select(ApiKey).where(ApiKey.tenant_id == uuid.UUID(user.tenant_id)))
    return [_to_out(k) for k in result.scalars().all()]


@router.post("", response_model=ApiKeyCreatedOut, status_code=201)
async def create_api_key(
    body: ApiKeyCreateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> ApiKeyCreatedOut:
    # High-entropy random token, not a user password — a fast hash (sha256)
    # is the right call here, not bcrypt's deliberately-slow KDF.
    plaintext = f"intz_{secrets.token_urlsafe(32)}"
    key_hash = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()
    key = ApiKey(
        tenant_id=uuid.UUID(user.tenant_id),
        name=body.name,
        key_hash=key_hash,
        key_preview=plaintext[-4:],
        scopes=body.scopes,
    )
    db.add(key)
    await db.flush()
    await db.refresh(key)
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="api_key.created",
        target_type="api_key",
        target_id=str(key.id),
        metadata={"name": key.name, "scopes": key.scopes},
    )
    return ApiKeyCreatedOut(**_to_out(key).model_dump(), key=plaintext)


@router.delete("/{api_key_id}", status_code=204)
async def revoke_api_key(
    api_key_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    result = await db.execute(
        select(ApiKey).where(ApiKey.id == api_key_id, ApiKey.tenant_id == uuid.UUID(user.tenant_id))
    )
    key = result.scalar_one_or_none()
    if key is None:
        raise HTTPException(status_code=404, detail="api key not found")
    key.revoked_at = datetime.now(UTC)
    await db.flush()
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="api_key.revoked",
        target_type="api_key",
        target_id=str(key.id),
        metadata={"name": key.name},
    )


def _to_out(key: ApiKey) -> ApiKeyOut:
    return ApiKeyOut(
        id=key.id,
        name=key.name,
        scopes=key.scopes,
        key_preview=key.key_preview,
        created_at=key.created_at,
        revoked_at=key.revoked_at,
    )

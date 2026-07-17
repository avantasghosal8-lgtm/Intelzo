"""GET/PATCH /tenant (document/Phases/phase-2-multitenant-backend.md §4 —
promised there, never built; document/Phases/phase-3-portal-and-embed.md's
/settings profile tab and embed domain allowlist need it now).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..audit import record_audit_event
from ..models import Tenant, TelephonyEndpoint
from ..schemas import TenantOut, TenantUpdateIn
from .runtime_config import invalidate_runtime_config_cache

router = APIRouter(tags=["tenant"])


@router.get("/tenant", response_model=TenantOut)
async def get_tenant(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Tenant:
    tenant = await db.get(Tenant, uuid.UUID(user.tenant_id))
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    return tenant


@router.patch("/tenant", response_model=TenantOut)
async def update_tenant(
    body: TenantUpdateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Tenant:
    tenant = await db.get(Tenant, uuid.UUID(user.tenant_id))
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    changed_fields = body.model_dump(exclude_none=True)
    for field, value in changed_fields.items():
        setattr(tenant, field, value)
    await db.flush()
    await db.refresh(tenant)
    if "holidays" in changed_fields or "name" in changed_fields:
        # Both are baked into resolved runtime configs (holiday notice /
        # {{tenant_name}} templating) — flush every endpoint's cache entry
        # so the very next call uses the new values, not up-to-60s-stale ones.
        eps = await db.execute(
            select(TelephonyEndpoint).where(TelephonyEndpoint.tenant_id == tenant.id)
        )
        for ep in eps.scalars().all():
            await invalidate_runtime_config_cache(ep.address)
    # embed_allowed_origins changing affects whether POST /embed-tokens
    # accepts a given Origin, but that check happens live against the DB
    # (not cached), so nothing else to invalidate here — unlike
    # voice_config/call_flow changes which do go through the 60s
    # runtime-config cache (see routers/call_flows.py, voice_configs.py).
    if "embed_allowed_origins" in changed_fields:
        await record_audit_event(
            db,
            tenant_id=uuid.UUID(user.tenant_id),
            actor_type="user",
            actor_id=user.sub,
            action="tenant.embed_allowed_origins_updated",
            target_type="tenant",
            target_id=user.tenant_id,
            metadata={"embed_allowed_origins": tenant.embed_allowed_origins},
        )
    return tenant

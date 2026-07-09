from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..db import owner_session
from ..models import DidPool, TelephonyEndpoint
from ..schemas import TelephonyEndpointIn, TelephonyEndpointOut, TelephonyEndpointUpdateIn
from .runtime_config import invalidate_runtime_config_cache

router = APIRouter(prefix="/telephony-endpoints", tags=["telephony-endpoints"])


@router.get("", response_model=list[TelephonyEndpointOut])
async def list_endpoints(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[TelephonyEndpoint]:
    result = await db.execute(
        select(TelephonyEndpoint).where(TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id))
    )
    return list(result.scalars().all())


@router.post("", response_model=TelephonyEndpointOut, status_code=201)
async def create_endpoint(
    body: TelephonyEndpointIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> TelephonyEndpoint:
    if body.kind != "web_embed" and not body.address:
        raise HTTPException(
            status_code=422, detail="address is required for pstn_did/sip_uri endpoints"
        )

    if body.kind == "pstn_did":
        # Phase 4 (document/Phases/phase-4-telephony-and-sip.md §3): numbers
        # come from the platform-owned pool, not hand-typed — a tenant can
        # only stand up an endpoint on a number actually assigned to them,
        # closing off "type in any DID and fight over the global uniqueness
        # constraint" as an attack/mistake vector.
        async with owner_session() as owner_db:
            result = await owner_db.execute(
                select(DidPool).where(
                    DidPool.number == body.address,
                    DidPool.assigned_tenant_id == uuid.UUID(user.tenant_id),
                    DidPool.status == "assigned",
                )
            )
            if result.scalar_one_or_none() is None:
                raise HTTPException(
                    status_code=422,
                    detail="this number isn't assigned to your workspace — assign it first under Settings → Phone numbers",
                )

    address = body.address
    if body.kind == "web_embed" and not address:
        # Auto-generate (doc's emb_a1b2c3 example format) so tenant admins
        # never hand-type a globally-unique string. Checked via owner_session
        # (bypasses RLS, sees all tenants) since the uniqueness constraint is
        # global, not per-tenant — the request's own tenant-scoped `db`
        # session would only see this tenant's rows and could pass a
        # candidate another tenant already holds.
        address = await _generate_unique_embed_address()

    fields = body.model_dump()
    fields["address"] = address
    ep = TelephonyEndpoint(tenant_id=uuid.UUID(user.tenant_id), status="active", **fields)
    db.add(ep)
    try:
        await db.flush()
    except IntegrityError as e:
        # address is globally unique (phase-2 doc §3) — a real, expected 409
        # for an explicitly-chosen address; astronomically unlikely for an
        # auto-generated one given the owner_session pre-check above.
        raise HTTPException(status_code=409, detail="address already in use") from e
    await db.refresh(ep)
    return ep


async def _generate_unique_embed_address() -> str:
    async with owner_session() as owner_db:
        for _ in range(5):
            candidate = f"emb_{secrets.token_hex(6)}"
            existing = await owner_db.execute(
                select(TelephonyEndpoint.id).where(TelephonyEndpoint.address == candidate)
            )
            if existing.scalar_one_or_none() is None:
                return candidate
    raise HTTPException(status_code=500, detail="could not generate a unique embed address")


@router.patch("/{endpoint_id}", response_model=TelephonyEndpointOut)
async def update_endpoint(
    endpoint_id: uuid.UUID,
    body: TelephonyEndpointUpdateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> TelephonyEndpoint:
    ep = await _get_or_404(db, endpoint_id, user)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(ep, field, value)
    await db.flush()
    await db.refresh(ep)
    # Bug fix (same class as call_flows.py's publish fix): reassigning a
    # config/flow/status must invalidate the 60s runtime-config cache or the
    # agent keeps using the old resolved config for up to a minute.
    await invalidate_runtime_config_cache(ep.address)
    return ep


@router.delete("/{endpoint_id}", status_code=204)
async def delete_endpoint(
    endpoint_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    ep = await _get_or_404(db, endpoint_id, user)
    await db.delete(ep)
    await invalidate_runtime_config_cache(ep.address)


async def _get_or_404(
    db: AsyncSession, endpoint_id: uuid.UUID, user: auth_lib.TokenClaims
) -> TelephonyEndpoint:
    result = await db.execute(
        select(TelephonyEndpoint).where(
            TelephonyEndpoint.id == endpoint_id,
            TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id),
        )
    )
    ep = result.scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="endpoint not found")
    return ep

"""Phase 4 (document/Phases/phase-4-telephony-and-sip.md): DID pool
management (§3 — platform-owned inventory, dedicated per-tenant assignment)
and outbound calls (§4.1 — Plivo Call API, answered into the telephony
gateway's Stream flow).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..audit import record_audit_event
from ..db import owner_session
from ..models import Call, DidPool, TelephonyEndpoint
from ..plivo_client import place_call
from ..schemas import DidPoolOut, OutboundCallIn, OutboundCallOut
from ..settings import settings

router = APIRouter(tags=["telephony"])

_ACTIVE_CALL_STATUSES = {"queued", "ringing", "active"}


def _reactivate_if_cooled_down(pool_row: DidPool) -> None:
    """A `cooling_off` number becomes offerable again once its window has
    passed — checked on read rather than needing a scheduled job."""
    if pool_row.status == "cooling_off" and pool_row.cooling_off_until:
        if datetime.now(UTC) >= pool_row.cooling_off_until:
            pool_row.status = "available"
            pool_row.assigned_tenant_id = None
            pool_row.cooling_off_until = None


@router.get("/did-pool/available", response_model=list[DidPoolOut])
async def list_available_numbers(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
) -> list[DidPool]:
    async with owner_session() as db:
        result = await db.execute(select(DidPool).where(DidPool.status != "assigned"))
        rows = list(result.scalars().all())
        offerable = []
        for row in rows:
            _reactivate_if_cooled_down(row)
            if row.status == "available":
                offerable.append(row)
        await db.flush()
        return offerable


@router.get("/did-pool/mine", response_model=list[DidPoolOut])
async def list_my_numbers(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
) -> list[DidPool]:
    async with owner_session() as db:
        result = await db.execute(
            select(DidPool).where(
                DidPool.assigned_tenant_id == uuid.UUID(user.tenant_id), DidPool.status == "assigned"
            )
        )
        return list(result.scalars().all())


@router.post("/did-pool/{number}/assign", response_model=DidPoolOut)
async def assign_number(
    number: str,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
) -> DidPool:
    async with owner_session() as db:
        result = await db.execute(select(DidPool).where(DidPool.number == number).with_for_update())
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="number not found in pool")
        _reactivate_if_cooled_down(row)
        if row.status != "available":
            raise HTTPException(status_code=409, detail="number is no longer available")
        row.status = "assigned"
        row.assigned_tenant_id = uuid.UUID(user.tenant_id)
        row.assigned_at = datetime.now(UTC)
        row.cooling_off_until = None
        await db.flush()
        await db.refresh(row)
        await record_audit_event(
            db,
            tenant_id=uuid.UUID(user.tenant_id),
            actor_type="user",
            actor_id=user.sub,
            action="did.assigned",
            target_type="did_pool",
            target_id=number,
        )
        return row


@router.post("/did-pool/{number}/release", status_code=204)
async def release_number(
    number: str,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
) -> None:
    async with owner_session() as db:
        result = await db.execute(
            select(DidPool).where(
                DidPool.number == number, DidPool.assigned_tenant_id == uuid.UUID(user.tenant_id)
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="number not assigned to your workspace")
        # Endpoint(s) built on this number still exist and keep routing calls
        # until the tenant removes them from /endpoints — release only stops
        # new assignment eligibility, it doesn't cascade-delete endpoints.
        row.status = "cooling_off"
        row.cooling_off_until = datetime.now(UTC) + timedelta(days=settings.did_cooling_off_days)
        await db.flush()
        await record_audit_event(
            db,
            tenant_id=uuid.UUID(user.tenant_id),
            actor_type="user",
            actor_id=user.sub,
            action="did.released",
            target_type="did_pool",
            target_id=number,
        )


@router.post("/outbound-calls", response_model=OutboundCallOut, status_code=201)
async def create_outbound_call(
    body: OutboundCallIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Call:
    if not settings.plivo_auth_id or not settings.plivo_auth_token:
        raise HTTPException(status_code=501, detail="Plivo is not configured for this deployment")
    if not settings.telephony_gateway_base_url:
        raise HTTPException(status_code=501, detail="telephony gateway URL is not configured for this deployment")

    result = await db.execute(
        select(TelephonyEndpoint).where(
            TelephonyEndpoint.id == body.endpoint_id,
            TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id),
        )
    )
    endpoint = result.scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(status_code=404, detail="endpoint not found")
    if endpoint.kind != "pstn_did":
        raise HTTPException(status_code=422, detail="outbound calls need a pstn_did endpoint")
    if endpoint.status != "active":
        raise HTTPException(status_code=422, detail="endpoint is not active")

    active_count = await db.execute(
        select(Call).where(
            Call.tenant_id == uuid.UUID(user.tenant_id), Call.status.in_(_ACTIVE_CALL_STATUSES)
        )
    )
    if len(active_count.scalars().all()) >= settings.max_concurrent_outbound_calls_per_tenant:
        raise HTTPException(status_code=429, detail="too many concurrent calls for this workspace")

    call = Call(
        tenant_id=uuid.UUID(user.tenant_id),
        endpoint_id=endpoint.id,
        direction="outbound",
        caller_id=endpoint.address,
        callee_id=body.to_number,
        status="queued",
    )
    db.add(call)
    await db.flush()

    result = await place_call(
        auth_id=settings.plivo_auth_id,
        auth_token=settings.plivo_auth_token,
        from_number=endpoint.address,
        to_number=body.to_number,
        answer_url=f"{settings.telephony_gateway_base_url}/plivo/answer",
    )
    if not result.ok:
        call.status = "failed"
        call.outcome = {"error": result.error}
        await db.flush()
        await db.refresh(call)
        return call

    call.status = "ringing"
    await db.flush()
    await db.refresh(call)
    return call


@router.get("/outbound-calls/{call_id}", response_model=OutboundCallOut)
async def get_outbound_call(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Call:
    result = await db.execute(
        select(Call).where(Call.id == call_id, Call.tenant_id == uuid.UUID(user.tenant_id))
    )
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    return call

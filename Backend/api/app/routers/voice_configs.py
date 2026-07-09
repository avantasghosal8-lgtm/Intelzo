from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..models import TelephonyEndpoint, VoiceConfig
from ..schemas import VoiceConfigIn, VoiceConfigOut
from .runtime_config import invalidate_runtime_config_cache

router = APIRouter(prefix="/voice-configs", tags=["voice-configs"])

# Defense in depth (phase-2 doc §3): RLS already scopes every query to the
# caller's tenant, but every query here still filters by tenant_id
# explicitly too — a missing filter should never be the only thing standing
# between a bug and a cross-tenant leak.


@router.get("", response_model=list[VoiceConfigOut])
async def list_voice_configs(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[VoiceConfig]:
    result = await db.execute(
        select(VoiceConfig).where(VoiceConfig.tenant_id == uuid.UUID(user.tenant_id))
    )
    return list(result.scalars().all())


@router.get("/{voice_config_id}", response_model=VoiceConfigOut)
async def get_voice_config(
    voice_config_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> VoiceConfig:
    result = await db.execute(
        select(VoiceConfig).where(
            VoiceConfig.id == voice_config_id, VoiceConfig.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    vc = result.scalar_one_or_none()
    if vc is None:
        raise HTTPException(status_code=404, detail="voice config not found")
    return vc


@router.post("", response_model=VoiceConfigOut, status_code=201)
async def create_voice_config(
    body: VoiceConfigIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> VoiceConfig:
    vc = VoiceConfig(tenant_id=uuid.UUID(user.tenant_id), **body.model_dump())
    db.add(vc)
    await db.flush()
    await db.refresh(vc)
    return vc


@router.patch("/{voice_config_id}", response_model=VoiceConfigOut)
async def update_voice_config(
    voice_config_id: uuid.UUID,
    body: VoiceConfigIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> VoiceConfig:
    result = await db.execute(
        select(VoiceConfig).where(
            VoiceConfig.id == voice_config_id, VoiceConfig.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    vc = result.scalar_one_or_none()
    if vc is None:
        raise HTTPException(status_code=404, detail="voice config not found")
    for field, value in body.model_dump().items():
        setattr(vc, field, value)
    await db.flush()
    await db.refresh(vc)

    # Bug fix (same class as call_flows.py's publish fix and
    # telephony_endpoints.py's PATCH): editing a voice_config that an active
    # endpoint points at must invalidate that endpoint's runtime-config cache.
    endpoints = await db.execute(
        select(TelephonyEndpoint).where(
            TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id),
            TelephonyEndpoint.voice_config_id == voice_config_id,
            TelephonyEndpoint.status == "active",
        )
    )
    for ep in endpoints.scalars().all():
        await invalidate_runtime_config_cache(ep.address)

    return vc


@router.delete("/{voice_config_id}", status_code=204)
async def delete_voice_config(
    voice_config_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    result = await db.execute(
        select(VoiceConfig).where(
            VoiceConfig.id == voice_config_id, VoiceConfig.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    vc = result.scalar_one_or_none()
    if vc is None:
        raise HTTPException(status_code=404, detail="voice config not found")
    try:
        await db.delete(vc)
        await db.flush()
    except IntegrityError as e:
        raise HTTPException(
            status_code=409, detail="voice config is still in use by a telephony endpoint"
        ) from e

"""Embed widget + portal test-agent token minting
(document/Phases/phase-3-portal-and-embed.md §2, §4).

Uses `livekit-api` (pure JWT signing, no network call) so a structurally
correct token can be minted for real even though no LiveKit server exists
yet (self-hosted, deferred by the user) — gated behind a clean 501 while
`settings.livekit_api_key`/`livekit_api_secret` are blank, same honest-stub
posture as routers/calls.py's recording-url.

`POST /embed-tokens` genuinely can't go through the usual JWT+tenant_session
path — the caller is an anonymous website visitor, not a portal user — so it
resolves the embed_key -> tenant cross-tenant via `owner_session()`, same
justification as routers/auth.py's login and routers/runtime_config.py's
resolver.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from livekit import api as lk_api
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..db import owner_session
from ..models import TelephonyEndpoint, Tenant
from ..redis_client import redis
from ..schemas import EmbedTokenRequest, EmbedTokenResponse
from ..settings import settings

logger = logging.getLogger("app.embed_tokens")

router = APIRouter(tags=["embed-tokens"])


@router.post("/embed-tokens", response_model=EmbedTokenResponse)
async def create_embed_token(body: EmbedTokenRequest, origin: str | None = Header(None)) -> EmbedTokenResponse:
    async with owner_session() as db:
        result = await db.execute(
            select(TelephonyEndpoint).where(TelephonyEndpoint.address == body.embed_key)
        )
        endpoint = result.scalar_one_or_none()
        if endpoint is None or endpoint.kind != "web_embed" or endpoint.status != "active":
            raise HTTPException(status_code=403, detail="invalid embed key")
        tenant = await db.get(Tenant, endpoint.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=403, detail="invalid embed key")
        tenant_id, endpoint_id = tenant.id, endpoint.id
        allowed_origins = tenant.embed_allowed_origins

    # Empty allowlist denies everything (safe-by-default) — a tenant must
    # explicitly configure at least one origin in /settings before the
    # widget works anywhere. Exact match only, no wildcard/subdomains in v1.
    if not allowed_origins or origin not in allowed_origins:
        raise HTTPException(status_code=403, detail="origin not allowed for this embed key")

    rate_key = f"ratelimit:embed:{body.embed_key}:{int(time.time() // 60)}"
    count = await redis.incr(rate_key)
    if count == 1:
        await redis.expire(rate_key, 65)
    if count > settings.embed_rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="rate limit exceeded, try again shortly")

    return await _mint_token(tenant_id, endpoint_id, entry_point=body.embed_key)


@router.post("/test-agent-token", response_model=EmbedTokenResponse)
async def create_test_agent_token(
    endpoint_id: uuid.UUID = Query(...),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> EmbedTokenResponse:
    # JWT already proves the caller owns this tenant, so no Origin/allowlist/
    # rate-limit checks — those exist to gate an *anonymous* embed caller.
    result = await db.execute(
        select(TelephonyEndpoint).where(
            TelephonyEndpoint.id == endpoint_id, TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    endpoint = result.scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(status_code=404, detail="endpoint not found")
    return await _mint_token(endpoint.tenant_id, endpoint.id, entry_point=endpoint.address)


async def _mint_token(tenant_id: uuid.UUID, endpoint_id: uuid.UUID, *, entry_point: str) -> EmbedTokenResponse:
    if not settings.livekit_api_key or not settings.livekit_api_secret:
        raise HTTPException(status_code=501, detail="LiveKit is not configured yet")

    room = f"tenant-{tenant_id}-endpoint-{endpoint_id}-{uuid.uuid4().hex[:8]}"
    identity = f"web-{uuid.uuid4().hex[:8]}"
    room_metadata = json.dumps({"tenant_id": str(tenant_id), "endpoint_id": str(endpoint_id), "entry_point": entry_point})

    # Phase 4 (document/Phases/phase-4-telephony-and-sip.md §4): real
    # per-call routing needs the agent to read entry_point/tenant_id off
    # *room* metadata (participant-token metadata, set below, only carries
    # the caller's own identity to LiveKit, not room state the agent can
    # read before it knows which participant is "the caller"). Best-effort —
    # unlike AccessToken signing this is a real network call to LiveKit, so
    # it can fail whenever no server is reachable (this sandbox, always);
    # on any failure the token still mints exactly as before Phase 4, just
    # without the routing upgrade, so behavior is unchanged until a live
    # LiveKit server exists.
    try:
        async with lk_api.LiveKitAPI(
            settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
        ) as lk:
            await lk.room.create_room(lk_api.CreateRoomRequest(name=room, metadata=room_metadata))
    except Exception:
        logger.debug("best-effort room-metadata creation failed (no reachable LiveKit server?)", exc_info=True)

    token = (
        lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_grants(lk_api.VideoGrants(room_join=True, room=room))
        .with_metadata(json.dumps({"tenant_id": str(tenant_id), "endpoint_id": str(endpoint_id)}))
        .with_ttl(timedelta(seconds=settings.embed_token_ttl_seconds))
        .to_jwt()
    )
    return EmbedTokenResponse(livekit_url=settings.livekit_url, token=token, room=room)

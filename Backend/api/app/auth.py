"""Auth (document/Phases/phase-2-multitenant-backend.md §3, §6 task 3):
JWT for portal users, static shared-secret X-Service-Token for the agent and
other internal callers. Both end in a tenant-scoped DB session — there's no
route in this app that touches a tenant-owned table without going through
one of these first.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from .db import owner_session, service_session, tenant_session
from .logging_config import tenant_id_var
from .settings import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


class TokenClaims(BaseModel):
    sub: str  # user id
    tenant_id: str
    role: str  # owner|admin|viewer


def issue_jwt(claims: TokenClaims) -> str:
    payload = {
        **claims.model_dump(),
        "exp": datetime.now(UTC) + timedelta(minutes=settings.jwt_expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def _decode_with_rotation(token: str, *, previous: str) -> dict:
    """Tries the current `jwt_secret` first, then `jwt_secret_previous` if
    set — the fallback that makes secret rotation zero-downtime (see
    document/Runbooks/secret-rotation.md): tokens already issued under the
    old secret keep validating until they expire naturally, instead of
    every active session being force-logged-out the instant the secret
    changes."""
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        if not previous:
            raise
        return jwt.decode(token, previous, algorithms=[settings.jwt_algorithm])


def decode_jwt(token: str) -> TokenClaims:
    try:
        payload = _decode_with_rotation(token, previous=settings.jwt_secret_previous)
        return TokenClaims(sub=payload["sub"], tenant_id=payload["tenant_id"], role=payload["role"])
    except (jwt.PyJWTError, KeyError, ValidationError) as e:
        # KeyError/ValidationError: a structurally-different, still
        # correctly-signed token (Phase 5 introduced a second JWT shape,
        # PlatformAdminClaims — no tenant_id at all) must fail closed as a
        # clean 401 here, not bubble up as an unhandled 500.
        raise HTTPException(status_code=401, detail="Invalid or expired token") from e


async def get_current_user(authorization: str = Header(...)) -> TokenClaims:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Expected 'Authorization: Bearer <token>'")
    return decode_jwt(authorization.removeprefix("Bearer "))


async def get_db(user: TokenClaims = Depends(get_current_user)) -> AsyncGenerator[AsyncSession, None]:
    """The standard dependency for portal-facing routes: resolves the JWT,
    then hands back a session with RLS tenant context already set to the
    caller's own tenant — routes never see or choose a tenant_id themselves.
    """
    tenant_id_var.set(user.tenant_id)
    async with tenant_session(user.tenant_id) as session:
        yield session


_ROLE_RANK = {"viewer": 0, "admin": 1, "owner": 2}


def require_role(min_role: str):
    def _check(user: TokenClaims = Depends(get_current_user)) -> TokenClaims:
        if _ROLE_RANK.get(user.role, -1) < _ROLE_RANK.get(min_role, 99):
            raise HTTPException(status_code=403, detail=f"Requires role >= {min_role}")
        return user

    return _check


async def require_service_token(x_service_token: str = Header(...)) -> None:
    # Same current/previous rotation pattern as decode_jwt above — accepts
    # either during a rotation window instead of every internal caller
    # (the agent, the telephony gateway) needing its env var updated in lockstep.
    valid_tokens = {settings.service_token}
    if settings.service_token_previous:
        valid_tokens.add(settings.service_token_previous)
    if x_service_token not in valid_tokens:
        raise HTTPException(status_code=401, detail="Invalid service token")


async def get_service_db(
    tenant_id: uuid.UUID, _: None = Depends(require_service_token)
) -> AsyncGenerator[AsyncSession, None]:
    """The internal/agent equivalent of get_db — same RLS policies via the
    service_user DB role, tenant_id passed explicitly by the caller (the
    agent already knows which tenant a call belongs to) instead of coming
    from a JWT claim."""
    tenant_id_var.set(str(tenant_id))
    async with service_session(str(tenant_id)) as session:
        yield session


# --- Platform-admin auth (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
# §3a): a structurally separate identity from TokenClaims above — no
# tenant_id, a distinct `role`, its own login route (routers/admin_auth.py).
# Deliberately not an extension of require_role("owner"): that's "owner of
# *a* tenant", this is "not a tenant at all, acts across all of them". ---


class PlatformAdminClaims(BaseModel):
    sub: str  # platform_admins.id
    role: str = "platform_admin"


def issue_platform_admin_jwt(claims: PlatformAdminClaims) -> str:
    payload = {
        **claims.model_dump(),
        "exp": datetime.now(UTC) + timedelta(minutes=settings.jwt_expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_platform_admin_jwt(token: str) -> PlatformAdminClaims:
    try:
        payload = _decode_with_rotation(token, previous=settings.jwt_secret_previous)
        if payload.get("role") != "platform_admin":
            raise HTTPException(status_code=401, detail="Not a platform-admin token")
        return PlatformAdminClaims(sub=payload["sub"], role="platform_admin")
    except (jwt.PyJWTError, KeyError, ValidationError) as e:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from e


async def require_platform_admin(authorization: str = Header(...)) -> PlatformAdminClaims:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Expected 'Authorization: Bearer <token>'")
    return decode_platform_admin_jwt(authorization.removeprefix("Bearer "))


async def get_admin_db() -> AsyncGenerator[AsyncSession, None]:
    """The admin-router equivalent of get_db. Platform-admin routes are
    inherently cross-tenant by design (list every tenant, assign any
    tenant's plan, report margin across all of them) — RLS structurally
    can't apply to "no single tenant", so this uses the same owner role
    db.owner_session() already reserves for the one other legitimate
    cross-tenant case (routers/runtime_config.py's entry_point resolution).
    The security boundary here is require_platform_admin, not RLS."""
    async with owner_session() as session:
        yield session

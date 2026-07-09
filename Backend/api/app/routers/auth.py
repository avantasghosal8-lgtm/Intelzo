from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..db import owner_session
from ..models import Tenant, User
from ..rate_limit import rate_limit
from ..schemas import LoginRequest, LoginResponse, MeResponse
from ..settings import settings

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/login",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limit("login", limit_per_minute=lambda: settings.login_rate_limit_per_minute))],
)
async def login(body: LoginRequest) -> LoginResponse:
    # Login is the one place we genuinely don't know the tenant yet (email
    # alone doesn't determine it — tenant_id+email is the unique key, see
    # models.User), so this is the one route allowed to look across tenants,
    # via the owner role. Every route after this uses the JWT it issues.
    async with owner_session() as db:
        result = await db.execute(select(User).where(User.email == body.email))
        user = result.scalar_one_or_none()

    if user is None or not auth_lib.verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = auth_lib.issue_jwt(
        auth_lib.TokenClaims(sub=str(user.id), tenant_id=str(user.tenant_id), role=user.role)
    )
    return LoginResponse(access_token=token)


@router.get("/me", response_model=MeResponse)
async def me(
    user: auth_lib.TokenClaims = Depends(auth_lib.get_current_user),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> MeResponse:
    # email + tenant_name ride along for the portal shell (avatar, tenant
    # header) — one query instead of a second client round-trip.
    row = (
        await db.execute(
            select(User.email, Tenant.name)
            .join(Tenant, Tenant.id == User.tenant_id)
            .where(User.id == uuid.UUID(user.sub))
        )
    ).one_or_none()
    email, tenant_name = row if row is not None else ("", "")
    return MeResponse(
        user_id=user.sub,
        tenant_id=user.tenant_id,
        role=user.role,
        email=email,
        tenant_name=tenant_name,
    )

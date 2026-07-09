"""Platform-admin auth (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
§3a) — the login route for the new, structurally-separate cross-tenant
identity. Mirrors routers/auth.py's shape (login looks up by email across
everything, issues a JWT) but against `platform_admins`, not `users`, and
issues auth.PlatformAdminClaims tokens, not auth.TokenClaims ones.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from .. import auth as auth_lib
from ..db import owner_session
from ..models import PlatformAdmin
from ..rate_limit import rate_limit
from ..schemas import AdminLoginRequest, AdminLoginResponse, AdminMeResponse
from ..settings import settings

router = APIRouter(prefix="/admin", tags=["platform-admin"])


@router.post(
    "/auth/login",
    response_model=AdminLoginResponse,
    dependencies=[Depends(rate_limit("admin-login", limit_per_minute=lambda: settings.login_rate_limit_per_minute))],
)
async def admin_login(body: AdminLoginRequest) -> AdminLoginResponse:
    async with owner_session() as db:
        result = await db.execute(select(PlatformAdmin).where(PlatformAdmin.email == body.email))
        admin = result.scalar_one_or_none()
    if admin is None or not auth_lib.verify_password(body.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = auth_lib.issue_platform_admin_jwt(auth_lib.PlatformAdminClaims(sub=str(admin.id)))
    return AdminLoginResponse(access_token=token)


@router.get("/me", response_model=AdminMeResponse)
async def admin_me(
    admin: auth_lib.PlatformAdminClaims = Depends(auth_lib.require_platform_admin),
    db=Depends(auth_lib.get_admin_db),
) -> AdminMeResponse:
    row = await db.get(PlatformAdmin, uuid.UUID(admin.sub))
    if row is None:
        raise HTTPException(status_code=401, detail="platform admin no longer exists")
    return AdminMeResponse(admin_id=str(row.id), email=row.email)

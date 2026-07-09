"""GET /audit-log (Phase 6 §4: "surfaced in portal settings for tenant
owners"). Owner-role only — same rationale as routers/users.py: this is
who-did-what-to-my-workspace information, not a day-to-day admin view.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..models import AuditLog
from ..schemas import AuditLogOut

router = APIRouter(prefix="/audit-log", tags=["audit-log"])


@router.get("", response_model=list[AuditLogOut])
async def list_audit_log(
    action: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[AuditLog]:
    conditions = [AuditLog.tenant_id == uuid.UUID(user.tenant_id)]
    if action:
        conditions.append(AuditLog.action == action)
    result = await db.execute(
        select(AuditLog).where(*conditions).order_by(desc(AuditLog.created_at)).limit(limit).offset(offset)
    )
    return list(result.scalars().all())

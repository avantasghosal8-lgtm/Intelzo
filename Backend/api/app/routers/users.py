"""Owner-only user management (document/Phases/phase-3-portal-and-embed.md
§3: "/settings ... users & roles"; roles table: "admin: all but
billing/users" — so this whole router is owner-only, not admin+).

No email-invite flow exists (no SES/mail service in this stack) — an owner
creating a user sets a temp password directly and shares it out of band;
the portal UI must say so plainly rather than imply an invite email goes out.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..audit import record_audit_event
from ..models import User
from ..schemas import UserCreateIn, UserOut, UserUpdateIn

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
async def list_users(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[User]:
    result = await db.execute(select(User).where(User.tenant_id == uuid.UUID(user.tenant_id)))
    return list(result.scalars().all())


@router.post("", response_model=UserOut, status_code=201)
async def create_user(
    body: UserCreateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> User:
    new_user = User(
        tenant_id=uuid.UUID(user.tenant_id),
        email=body.email,
        password_hash=auth_lib.hash_password(body.password),
        role=body.role,
    )
    db.add(new_user)
    try:
        await db.flush()
    except IntegrityError as e:
        raise HTTPException(status_code=409, detail="a user with this email already exists") from e
    await db.refresh(new_user)
    return new_user


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> User:
    target = await _get_user_or_404(db, user_id, user)
    old_role = target.role
    if body.role is not None and body.role != "owner":
        await _reject_if_last_owner(db, user, target)
    if body.role is not None:
        target.role = body.role
    if body.password is not None:
        target.password_hash = auth_lib.hash_password(body.password)
    await db.flush()
    await db.refresh(target)
    if body.role is not None and body.role != old_role:
        await record_audit_event(
            db,
            tenant_id=uuid.UUID(user.tenant_id),
            actor_type="user",
            actor_id=user.sub,
            action="user.role_changed",
            target_type="user",
            target_id=str(target.id),
            metadata={"old_role": old_role, "new_role": body.role},
        )
    if body.password is not None:
        await record_audit_event(
            db,
            tenant_id=uuid.UUID(user.tenant_id),
            actor_type="user",
            actor_id=user.sub,
            action="user.password_reset",
            target_type="user",
            target_id=str(target.id),
        )
    return target


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("owner")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    if str(user_id) == user.sub:
        raise HTTPException(status_code=409, detail="cannot delete your own account")
    target = await _get_user_or_404(db, user_id, user)
    await _reject_if_last_owner(db, user, target)
    await db.delete(target)
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="user.deleted",
        target_type="user",
        target_id=str(user_id),
        metadata={"email": target.email},
    )


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID, user: auth_lib.TokenClaims) -> User:
    result = await db.execute(
        select(User).where(User.id == user_id, User.tenant_id == uuid.UUID(user.tenant_id))
    )
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="user not found")
    return target


async def _reject_if_last_owner(db: AsyncSession, user: auth_lib.TokenClaims, target: User) -> None:
    if target.role != "owner":
        return
    owner_count = (
        await db.execute(
            select(func.count())
            .select_from(User)
            .where(User.tenant_id == uuid.UUID(user.tenant_id), User.role == "owner")
        )
    ).scalar_one()
    if owner_count <= 1:
        raise HTTPException(status_code=409, detail="cannot remove the tenant's last owner")

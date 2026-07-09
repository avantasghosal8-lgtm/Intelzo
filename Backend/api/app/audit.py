"""Append-only config-change audit trail (Phase 6,
document/Phases/phase-6-observability-security-and-scale.md §4). One helper,
called from the security/compliance-relevant mutation points (user role
changes, API key issue/revoke, connector credential changes, embed
allowed-origins changes, DID claim/release, platform-admin plan
assignment) — not literally every mutating route in the app; see the phase-6
status note for the exact list and why it stops there.

`metadata` should hold structured fields useful for a "who did what"
review (ids, emails, old/new enum values, counts) — never call/transcript
content or unencrypted credentials, same class of rule enforced for request
logging in app/logging_config.py (that one's about live call content, this
one's about secrets; ordinary business metadata like an email address is
exactly what an audit trail is for).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditLog


async def record_audit_event(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_type: Literal["user", "platform_admin", "service"],
    actor_id: str,
    action: str,
    target_type: str,
    target_id: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata_=metadata or {},
        )
    )
    await db.flush()

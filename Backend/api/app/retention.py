"""Recording retention (Phase 6 §4: "per-tenant configurable retention for
recordings/transcripts (default 90 d, S3 lifecycle + delete job)"). Daily
job — same APScheduler pattern as the nightly usage rollup / monthly
invoice jobs in app/main.py — that deletes the S3 object for any call whose
recording has aged past the *owning tenant's own*
`Tenant.recording_retention_days` and clears `recording_s3_key`, so a stale
presigned-URL request 404s afterwards instead of ever succeeding again.

Transcript retention is NOT handled here — transcripts feed Call
Intelligence's search (Phase 3.5) and deleting them is a product decision,
not just an engineering one (see Tenant.recording_retention_days' own
docstring) — a deliberate, documented scope line, not an oversight.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .db import owner_session
from .models import Call, Tenant
from .object_storage import get_s3_client, is_configured
from .settings import settings

logger = logging.getLogger("app.retention")


async def purge_expired_recordings() -> int:
    if not is_configured():
        return 0

    deleted = 0
    async with owner_session() as db:
        tenants = (await db.execute(select(Tenant.id, Tenant.recording_retention_days))).all()
        client = get_s3_client()
        for tenant_id, retention_days in tenants:
            cutoff = datetime.now(UTC) - timedelta(days=retention_days)
            result = await db.execute(
                select(Call).where(
                    Call.tenant_id == tenant_id,
                    Call.recording_s3_key.is_not(None),
                    Call.started_at < cutoff,
                )
            )
            for call in result.scalars().all():
                try:
                    client.delete_object(Bucket=settings.object_storage_bucket, Key=call.recording_s3_key)
                except Exception:
                    logger.exception(
                        "failed to delete recording for call %s (key=%s)", call.id, call.recording_s3_key
                    )
                    continue
                call.recording_s3_key = None
                deleted += 1
    return deleted

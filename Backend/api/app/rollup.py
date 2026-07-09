"""usage_events -> usage_metrics_monthly rollup (phase-2 doc §6 task 7).

Two sources aggregated per tenant/month, not one: usage_events (STT/TTS/LLM,
provider-metered) and calls (count + minutes, already captured directly on
the Call row via duration_seconds — there's no separate "call_minutes"
usage_event, that would just be duplicating data already on `calls`).

APScheduler in-process for now; a K8s CronJob replaces this in Phase 6
(still TODO — deferred with the rest of AWS infra).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .db import owner_session
from .models import Call, UsageEvent, UsageMetricsMonthly


async def rollup_usage_for_month(month: str) -> int:
    """month: 'YYYY-MM'. Upserts usage_metrics_monthly for every tenant with
    activity that month. Returns the number of tenant rows written."""
    async with owner_session() as db:
        usage_rows = await db.execute(
            select(
                UsageEvent.tenant_id,
                func.sum(
                    case((UsageEvent.metric == "stt_seconds", UsageEvent.quantity), else_=0)
                ).label("stt_seconds"),
                func.sum(
                    case((UsageEvent.metric == "tts_characters", UsageEvent.quantity), else_=0)
                ).label("tts_characters"),
                func.sum(
                    case((UsageEvent.metric == "llm_tokens", UsageEvent.quantity), else_=0)
                ).label("llm_tokens"),
            )
            .where(func.to_char(UsageEvent.occurred_at, "YYYY-MM") == month)
            .group_by(UsageEvent.tenant_id)
        )
        usage_by_tenant = {row.tenant_id: row for row in usage_rows}

        calls_rows = await db.execute(
            select(
                Call.tenant_id,
                func.count(Call.id).label("calls_count"),
                func.coalesce(func.sum(Call.duration_seconds), 0).label("duration_seconds_sum"),
            )
            .where(func.to_char(Call.started_at, "YYYY-MM") == month)
            .group_by(Call.tenant_id)
        )
        calls_by_tenant = {row.tenant_id: row for row in calls_rows}

        tenant_ids: set[uuid.UUID] = set(usage_by_tenant) | set(calls_by_tenant)

        for tenant_id in tenant_ids:
            u = usage_by_tenant.get(tenant_id)
            c = calls_by_tenant.get(tenant_id)
            values = {
                "tenant_id": tenant_id,
                "month": month,
                "calls_count": c.calls_count if c else 0,
                "call_minutes": (c.duration_seconds_sum / 60) if c else 0,
                "stt_seconds": u.stt_seconds if u else 0,
                "tts_characters": u.tts_characters if u else 0,
                "llm_tokens": u.llm_tokens if u else 0,
            }
            stmt = pg_insert(UsageMetricsMonthly).values(**values)
            stmt = stmt.on_conflict_do_update(
                index_elements=["tenant_id", "month"],
                set_={
                    "calls_count": stmt.excluded.calls_count,
                    "call_minutes": stmt.excluded.call_minutes,
                    "stt_seconds": stmt.excluded.stt_seconds,
                    "tts_characters": stmt.excluded.tts_characters,
                    "llm_tokens": stmt.excluded.llm_tokens,
                    "computed_at": func.now(),
                },
            )
            await db.execute(stmt)

        return len(tenant_ids)


async def rollup_current_month() -> int:
    return await rollup_usage_for_month(datetime.now(UTC).strftime("%Y-%m"))

"""Portal-facing usage API (document/Phases/phase-3-portal-and-embed.md §3/§4:
`GET /usage/daily`, `/dashboard`'s KPI tiles + `/usage`'s charts).

Reads `usage_events`/`calls` directly (day-grained), not
`usage_metrics_monthly` — that table is only refreshed nightly/on-demand
(app/rollup.py) and would make "today" look stale; it stays reserved for
Phase 5 billing reconciliation, not live portal display.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..models import Call, Plan, Tenant, UsageEvent
from ..schemas import PlanOut, UsageDailyOut, UsageDailyPoint, UsageSummaryOut

router = APIRouter(prefix="/usage", tags=["usage"])


async def _daily_points(
    db: AsyncSession, tenant_id: uuid.UUID, from_: datetime, to: datetime
) -> list[UsageDailyPoint]:
    usage_rows = await db.execute(
        select(
            func.to_char(UsageEvent.occurred_at, "YYYY-MM-DD").label("day"),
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
        .where(
            UsageEvent.tenant_id == tenant_id,
            UsageEvent.occurred_at >= from_,
            UsageEvent.occurred_at <= to,
        )
        .group_by("day")
    )
    usage_by_day = {row.day: row for row in usage_rows}

    calls_rows = await db.execute(
        select(
            func.to_char(Call.started_at, "YYYY-MM-DD").label("day"),
            func.count(Call.id).label("calls_count"),
            func.coalesce(func.sum(Call.duration_seconds), 0).label("duration_seconds_sum"),
        )
        .where(Call.tenant_id == tenant_id, Call.started_at >= from_, Call.started_at <= to)
        .group_by("day")
    )
    calls_by_day = {row.day: row for row in calls_rows}

    days = sorted(set(usage_by_day) | set(calls_by_day))
    return [
        UsageDailyPoint(
            date=day,
            calls_count=calls_by_day[day].calls_count if day in calls_by_day else 0,
            call_minutes=(
                float(calls_by_day[day].duration_seconds_sum) / 60 if day in calls_by_day else 0.0
            ),
            stt_seconds=float(usage_by_day[day].stt_seconds) if day in usage_by_day else 0.0,
            tts_characters=float(usage_by_day[day].tts_characters) if day in usage_by_day else 0.0,
            llm_tokens=float(usage_by_day[day].llm_tokens) if day in usage_by_day else 0.0,
        )
        for day in days
    ]


@router.get("/daily", response_model=UsageDailyOut)
async def usage_daily(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = Query(None),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> UsageDailyOut:
    tenant_id = uuid.UUID(user.tenant_id)
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(days=30))
    points = await _daily_points(db, tenant_id, from_, to)
    return UsageDailyOut(
        from_date=from_.strftime("%Y-%m-%d"), to_date=to.strftime("%Y-%m-%d"), points=points
    )


# Declared before any future "/{something}" path-param route on this router
# would need it — same ordering gotcha as routers/calls.py's export.csv.
@router.get("/daily/export.csv")
async def export_usage_csv(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = Query(None),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Response:
    tenant_id = uuid.UUID(user.tenant_id)
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(days=30))
    points = await _daily_points(db, tenant_id, from_, to)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["date", "calls_count", "call_minutes", "stt_seconds", "tts_characters", "llm_tokens"])
    for p in points:
        writer.writerow(
            [p.date, p.calls_count, p.call_minutes, p.stt_seconds, p.tts_characters, p.llm_tokens]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=usage.csv"},
    )


@router.get("/summary", response_model=UsageSummaryOut)
async def usage_summary(
    month: str | None = Query(None),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> UsageSummaryOut:
    tenant_id = uuid.UUID(user.tenant_id)
    now = datetime.now(UTC)
    month = month or now.strftime("%Y-%m")
    today = now.strftime("%Y-%m-%d")

    calls_today = (
        await db.execute(
            select(func.count())
            .select_from(Call)
            .where(
                Call.tenant_id == tenant_id,
                func.to_char(Call.started_at, "YYYY-MM-DD") == today,
            )
        )
    ).scalar_one()

    calls_row = (
        await db.execute(
            select(
                func.count(Call.id).label("calls_count"),
                func.coalesce(func.sum(Call.duration_seconds), 0).label("duration_seconds_sum"),
                func.count(Call.id)
                .filter(Call.ended_at.is_not(None))
                .label("terminal_count"),
                func.count(Call.id).filter(Call.status == "completed").label("completed_count"),
            ).where(Call.tenant_id == tenant_id, func.to_char(Call.started_at, "YYYY-MM") == month)
        )
    ).one()

    usage_row = (
        await db.execute(
            select(
                func.sum(
                    case((UsageEvent.metric == "stt_seconds", UsageEvent.quantity), else_=0)
                ).label("stt_seconds"),
                func.sum(
                    case((UsageEvent.metric == "tts_characters", UsageEvent.quantity), else_=0)
                ).label("tts_characters"),
                func.sum(
                    case((UsageEvent.metric == "llm_tokens", UsageEvent.quantity), else_=0)
                ).label("llm_tokens"),
            ).where(
                UsageEvent.tenant_id == tenant_id,
                func.to_char(UsageEvent.occurred_at, "YYYY-MM") == month,
            )
        )
    ).one()

    call_minutes_mtd = float(calls_row.duration_seconds_sum) / 60
    success_rate_pct = (
        (calls_row.completed_count / calls_row.terminal_count * 100)
        if calls_row.terminal_count
        else None
    )

    tenant = await db.get(Tenant, tenant_id)
    plan: Plan | None = await db.get(Plan, tenant.plan_id) if tenant and tenant.plan_id else None
    plan_minutes_usage_pct = (
        (call_minutes_mtd / plan.included_call_minutes * 100)
        if plan and plan.included_call_minutes
        else None
    )

    return UsageSummaryOut(
        calls_today=calls_today,
        calls_count_mtd=calls_row.calls_count,
        call_minutes_mtd=call_minutes_mtd,
        stt_seconds_mtd=float(usage_row.stt_seconds or 0),
        tts_characters_mtd=float(usage_row.tts_characters or 0),
        llm_tokens_mtd=float(usage_row.llm_tokens or 0),
        success_rate_pct=success_rate_pct,
        plan=PlanOut.model_validate(plan) if plan else None,
        plan_minutes_usage_pct=plan_minutes_usage_pct,
    )

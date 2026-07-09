"""Tenant-facing plan/usage route (Phase 5 §5): `GET /plan` — "tenant's
plan, current usage %, projected month-end". Distinct from routers/usage.py's
existing `GET /usage/summary` (Phase 3, day-grained raw usage numbers) — this
is the plan-overlay view that mirrors exactly what app/billing.py's
enforcement (routers/runtime_config.py) is checking against, read from the
same Redis running counters rather than a separate Postgres aggregation, so
what a tenant sees here can't drift from what's actually gating their calls.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from .. import billing, usage_counters
from ..models import Plan
from ..schemas import PlanOut, PlanUsageOut

router = APIRouter(tags=["billing"])


@router.get("/plan", response_model=PlanUsageOut)
async def get_plan_usage(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> PlanUsageOut:
    tenant_id = uuid.UUID(user.tenant_id)
    subscription = await billing.get_active_subscription(db, tenant_id)
    limits = await billing.get_plan_limits(tenant_id)
    plan = await db.get(Plan, uuid.UUID(limits["plan_id"])) if limits else None

    month = usage_counters.current_month()
    usage = await usage_counters.get_all(tenant_id, month=month)

    def pct(used: float, included_key: str) -> float | None:
        if limits is None:
            return None
        included = limits[included_key]
        return (used / included * 100) if included else None

    call_pct = pct(usage["call_minutes"], "included_call_minutes")
    stt_pct = pct(usage["stt_seconds"], "included_stt_seconds")
    tts_pct = pct(usage["tts_characters"], "included_tts_chars")
    known_pcts = [p for p in (call_pct, stt_pct, tts_pct) if p is not None]
    soft_limit_pct = limits["soft_pct"] if limits else billing.DEFAULT_SOFT_PCT
    hard_limit_pct = limits["hard_pct"] if limits else billing.DEFAULT_HARD_PCT

    now = datetime.now(UTC)
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    projected_call_minutes = usage["call_minutes"] / now.day * days_in_month if now.day else None

    return PlanUsageOut(
        plan=PlanOut.model_validate(plan) if plan else None,
        subscription_status=subscription.status if subscription else None,
        month=month,
        call_minutes_used=usage["call_minutes"],
        call_minutes_pct=call_pct,
        stt_seconds_used=usage["stt_seconds"],
        stt_seconds_pct=stt_pct,
        tts_characters_used=usage["tts_characters"],
        tts_characters_pct=tts_pct,
        projected_call_minutes_month_end=projected_call_minutes,
        soft_limit_pct=soft_limit_pct,
        hard_limit_pct=hard_limit_pct,
        over_soft_limit=bool(known_pcts) and max(known_pcts) >= soft_limit_pct,
        over_hard_limit=bool(known_pcts) and max(known_pcts) >= hard_limit_pct,
    )

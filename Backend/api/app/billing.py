"""Phase 5 core billing logic (document/Phases/phase-5-usage-billing-and-costs.md).

Three responsibilities live here rather than spread across routers, because
they're all really the same concept ("what plan is this tenant on, and what
does that mean right now") viewed from different callers:

1. `assign_plan()` — §3a's one narrow function both the manual-admin path
   (routers/admin.py) and, later, a payment-gateway webhook call into.
2. Plan-limit enforcement (`check_plan_enforcement`, hit from
   routers/runtime_config.py's hot path) and the soft-alert check
   (`check_and_notify_usage_threshold`, hit from routers/internal.py's
   usage-ingest paths) — both read the same Redis-cached plan limits so
   neither touches Postgres on a cache hit.
3. Margin/invoice generation (`compute_margin_report`,
   `generate_invoices_for_month`) — read-mostly reporting, no hot path
   concerns, always via owner_session since they're inherently cross-tenant.
"""

from __future__ import annotations

import functools
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import yaml
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from . import usage_counters
from .db import owner_session
from .metrics import usage_alert_dispatch_total
from .models import Connector, Invoice, Plan, Subscription, Tenant, UsageAlert, UsageMetricsMonthly, User
from .redis_client import redis

_VENDOR_RATES_PATH = Path(__file__).resolve().parent.parent / "vendor_rates.yaml"
_PLAN_CACHE_PREFIX = "planlimits:"
_PLAN_CACHE_TTL_SECONDS = 300  # short TTL as defense-in-depth; assign_plan() also invalidates explicitly
DEFAULT_SOFT_PCT = 80
DEFAULT_HARD_PCT = 110


@functools.lru_cache(maxsize=1)
def vendor_rates() -> dict:
    with open(_VENDOR_RATES_PATH) as f:
        return yaml.safe_load(f)


# --- Plan assignment (§3a) ---------------------------------------------


async def assign_plan(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    plan_id: uuid.UUID,
    *,
    source: str,
    actor: str | None = None,
) -> Subscription:
    """Creates the tenant's new active `Subscription` row, supersedes any
    previous one, and keeps `Tenant.plan_id` in sync (existing code —
    routers/usage.py's summary, scripts/seed.py — reads that field directly;
    `subscriptions` is the auditable history/status source of truth, not a
    replacement for it). `db` must be an owner-role session: this is
    inherently cross-tenant (the caller may not be a member of `tenant_id`
    at all — that's the whole point of a platform admin), so RLS can't be
    the enforcement point here the way it is everywhere else in this app.
    """
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="plan not found")
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    existing = await db.execute(
        select(Subscription).where(Subscription.tenant_id == tenant_id, Subscription.status == "active")
    )
    for row in existing.scalars().all():
        row.status = "superseded"

    now = datetime.now(UTC)
    subscription = Subscription(
        tenant_id=tenant_id,
        plan_id=plan_id,
        period_start=now,
        period_end=_next_month_start(now),
        status="active",
        source=source,
        actor=actor,
    )
    db.add(subscription)
    tenant.plan_id = plan_id
    await db.flush()
    await db.refresh(subscription)
    await invalidate_plan_cache(tenant_id)
    return subscription


async def get_active_subscription(db: AsyncSession, tenant_id: uuid.UUID) -> Subscription | None:
    result = await db.execute(
        select(Subscription).where(Subscription.tenant_id == tenant_id, Subscription.status == "active")
    )
    return result.scalar_one_or_none()


def _next_month_start(dt: datetime) -> datetime:
    if dt.month == 12:
        return dt.replace(year=dt.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return dt.replace(month=dt.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)


# --- Plan-limits cache + enforcement (§3/§4) -----------------------------


async def invalidate_plan_cache(tenant_id: uuid.UUID | str) -> None:
    await redis.delete(f"{_PLAN_CACHE_PREFIX}{tenant_id}")


async def get_plan_limits(tenant_id: uuid.UUID | str) -> dict | None:
    """Redis-cached `{included_*, soft_pct, hard_pct}` for a tenant's active
    plan, `None` if the tenant has no plan assigned (unmetered — matches
    pre-Phase-5 behavior, not a new default anyone opted into). Caches the
    "no plan" result too (as the literal string "null"), so a plan-less
    tenant doesn't cause a Postgres round trip on every single call."""
    cache_key = f"{_PLAN_CACHE_PREFIX}{tenant_id}"
    cached = await redis.get(cache_key)
    if cached is not None:
        return None if cached == "null" else json.loads(cached)

    limits = await _load_plan_limits_from_db(uuid.UUID(str(tenant_id)))
    await redis.set(cache_key, json.dumps(limits) if limits else "null", ex=_PLAN_CACHE_TTL_SECONDS)
    return limits


async def _load_plan_limits_from_db(tenant_id: uuid.UUID) -> dict | None:
    async with owner_session() as db:
        tenant = await db.get(Tenant, tenant_id)
        if tenant is None or tenant.plan_id is None:
            return None
        plan = await db.get(Plan, tenant.plan_id)
        if plan is None:
            return None
        return {
            "plan_id": str(plan.id),
            "included_call_minutes": plan.included_call_minutes,
            "included_stt_seconds": plan.included_stt_seconds,
            "included_tts_chars": plan.included_tts_chars,
            "soft_pct": plan.overage_policy.get("soft_pct", DEFAULT_SOFT_PCT),
            "hard_pct": plan.overage_policy.get("hard_pct", DEFAULT_HARD_PCT),
        }


def _pct(used: float, included: int) -> float:
    return (used / included * 100) if included else 0.0


async def check_plan_enforcement(tenant_id: uuid.UUID | str) -> None:
    """Raises 402 if this tenant is over its plan's hard limit for the
    current month. Called from routers/runtime_config.py before the
    (separately Redis-cached) RuntimeConfig itself is returned, so a tenant
    who crosses the hard limit mid-cache-window is still blocked on their
    very next call rather than only once that cache happens to expire.
    Checks all three metered metrics (not just call minutes) — a tenant can
    blow through its TTS-character allowance from verbose responses without
    ever being anywhere near its minutes limit, and that's just as real a
    cost overrun."""
    limits = await get_plan_limits(tenant_id)
    if limits is None:
        return
    usage = await usage_counters.get_all(tenant_id)
    max_pct = max(
        _pct(usage["call_minutes"], limits["included_call_minutes"]),
        _pct(usage["stt_seconds"], limits["included_stt_seconds"]),
        _pct(usage["tts_characters"], limits["included_tts_chars"]),
    )
    if max_pct >= limits["hard_pct"]:
        raise HTTPException(
            status_code=402,
            detail="Plan usage limit exceeded for this billing period. Contact support to upgrade your plan.",
        )


async def check_and_notify_usage_threshold(db: AsyncSession, tenant_id: uuid.UUID, metric: str) -> None:
    """Fires at most once per (tenant, month, metric, threshold) — the
    `usage_alerts` unique constraint is the dedupe key — the moment a usage
    increment crosses the plan's soft_pct. Checked at ingest time
    (routers/internal.py), not on runtime-config's hot path: usage only
    changes when it's actually recorded, so that's the only point a
    *new* crossing can happen."""
    limits = await get_plan_limits(tenant_id)
    if limits is None:
        return
    included = {
        "call_minutes": limits["included_call_minutes"],
        "stt_seconds": limits["included_stt_seconds"],
        "tts_characters": limits["included_tts_chars"],
    }[metric]
    if not included:
        return

    month = usage_counters.current_month()
    used = await usage_counters.get(tenant_id, metric, month=month)
    if _pct(used, included) < limits["soft_pct"]:
        return

    stmt = (
        pg_insert(UsageAlert)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            month=month,
            metric=metric,
            threshold_pct=limits["soft_pct"],
        )
        .on_conflict_do_nothing(constraint="uq_usage_alerts_dedupe")
    )
    result = await db.execute(stmt)
    if result.rowcount == 0:
        return  # already notified this tenant/month/metric/threshold — nothing new to send

    await _dispatch_usage_alert(db, tenant_id, metric, _pct(used, included), month)


async def _dispatch_usage_alert(db: AsyncSession, tenant_id: uuid.UUID, metric: str, pct: float, month: str) -> None:
    # Local import: routers/connectors.py doesn't import this module, but
    # routers/internal.py imports both — importing at module load time here
    # would only be a real problem if connectors.py ever imported billing.py
    # too, which it doesn't, but keeping it local avoids relying on that
    # staying true.
    from .routers.connectors import _dispatch

    result = await db.execute(select(Connector).where(Connector.tenant_id == tenant_id, Connector.status == "active"))
    # Only email_smtp/webhook: sms/whatsapp need a phone number as the
    # send target, and there's nowhere in this schema to get a tenant
    # owner's phone number from (Users only has email) — see status note.
    candidates = [c for c in result.scalars().all() if c.type in ("email_smtp", "webhook")]
    if not candidates:
        usage_alert_dispatch_total.labels(status="no_connector").inc()
        return  # the usage_alerts row above still stands as the record even with nothing to notify through
    connector = next((c for c in candidates if c.type == "email_smtp"), candidates[0])

    tenant = await db.get(Tenant, tenant_id)
    message = (
        f"{tenant.name if tenant else 'Your account'} has used {pct:.0f}% of its included "
        f"{metric.replace('_', ' ')} for {month}."
    )
    to_email = None
    if connector.type == "email_smtp":
        owner_result = await db.execute(
            select(User).where(User.tenant_id == tenant_id, User.role == "owner").limit(1)
        )
        owner = owner_result.scalar_one_or_none()
        to_email = (owner.email if owner else None) or connector.config.get("test_recipient")
        if to_email is None:
            usage_alert_dispatch_total.labels(status="no_connector").inc()
            return  # no address to send to — the usage_alerts row still stands as the record

    run = await _dispatch(
        db,
        connector,
        {
            "event": "usage_alert",
            "to": to_email,
            "subject": f"Intelzo usage alert: {metric.replace('_', ' ')} at {pct:.0f}% of plan",
            "message": message,
            "body": message,
        },
        trigger="usage_alert",
        call_id=None,
    )
    usage_alert_dispatch_total.labels(status=run.status).inc()


# --- Margin report + invoicing (§6 tasks 6/8) ----------------------------


async def compute_margin_report(month: str) -> list[dict]:
    rates = vendor_rates()
    async with owner_session() as db:
        tenants = (await db.execute(select(Tenant).where(Tenant.status == "active"))).scalars().all()
        active_tenant_count = len(tenants) or 1
        infra_share = rates["total_infra_cost_inr_month"] / active_tenant_count

        usage_by_tenant = {
            row.tenant_id: row
            for row in (
                await db.execute(select(UsageMetricsMonthly).where(UsageMetricsMonthly.month == month))
            )
            .scalars()
            .all()
        }
        plan_ids = {t.plan_id for t in tenants if t.plan_id}
        plans_by_id = (
            {p.id: p for p in (await db.execute(select(Plan).where(Plan.id.in_(plan_ids)))).scalars().all()}
            if plan_ids
            else {}
        )

        rows = []
        for tenant in tenants:
            plan = plans_by_id.get(tenant.plan_id) if tenant.plan_id else None
            usage = usage_by_tenant.get(tenant.id)
            stt_cost = (float(usage.stt_seconds) / 3600 if usage else 0.0) * rates["sarvam_stt_inr_per_hour"]
            tts_cost = (float(usage.tts_characters) / 10_000 if usage else 0.0) * rates["sarvam_tts_inr_per_10k_chars"]
            vendor_cost = stt_cost + tts_cost
            total_cost = vendor_cost + infra_share
            revenue = float(plan.price_inr_month) if plan else 0.0
            gross_margin = revenue - total_cost
            rows.append(
                {
                    "tenant_id": tenant.id,
                    "tenant_name": tenant.name,
                    "plan_name": plan.name if plan else None,
                    "revenue_inr": round(revenue, 2),
                    "stt_cost_inr": round(stt_cost, 2),
                    "tts_cost_inr": round(tts_cost, 2),
                    "infra_allocation_inr": round(infra_share, 2),
                    "vendor_cost_inr": round(vendor_cost, 2),
                    "total_cost_inr": round(total_cost, 2),
                    "gross_margin_inr": round(gross_margin, 2),
                    "gross_margin_pct": round(gross_margin / revenue * 100, 1) if revenue else None,
                }
            )
        return rows


async def generate_invoices_for_month(month: str) -> int:
    """Idempotent: a tenant/month that already has an invoice row is left
    untouched (no clobbering a since-issued/paid invoice on re-run) — see
    the migration's `uq_invoices_tenant_month`. Returns the number of *new*
    draft invoices created."""
    async with owner_session() as db:
        tenants = (await db.execute(select(Tenant).where(Tenant.plan_id.is_not(None)))).scalars().all()
        if not tenants:
            return 0
        plan_ids = {t.plan_id for t in tenants}
        plans_by_id = {p.id: p for p in (await db.execute(select(Plan).where(Plan.id.in_(plan_ids)))).scalars().all()}
        usage_by_tenant = {
            row.tenant_id: row
            for row in (
                await db.execute(select(UsageMetricsMonthly).where(UsageMetricsMonthly.month == month))
            )
            .scalars()
            .all()
        }

        created = 0
        for tenant in tenants:
            plan = plans_by_id.get(tenant.plan_id)
            if plan is None:
                continue
            usage = usage_by_tenant.get(tenant.id)
            call_minutes = float(usage.call_minutes) if usage else 0.0
            overage_minutes = max(0.0, call_minutes - plan.included_call_minutes)
            overage_rate = plan.overage_policy.get("overage_rates", {}).get("call_minute_inr", 0)
            overage_amount = round(overage_minutes * overage_rate, 2)

            line_items = [{"description": f"{plan.name} plan", "amount_inr": float(plan.price_inr_month)}]
            if overage_amount:
                line_items.append(
                    {
                        "description": (
                            f"Overage: {overage_minutes:.1f} call minutes over "
                            f"included {plan.included_call_minutes}"
                        ),
                        "amount_inr": overage_amount,
                    }
                )

            stmt = (
                pg_insert(Invoice)
                .values(
                    id=uuid.uuid4(),
                    tenant_id=tenant.id,
                    month=month,
                    plan_amount_inr=plan.price_inr_month,
                    overage_amount_inr=overage_amount,
                    line_items=line_items,
                    status="draft",
                )
                .on_conflict_do_nothing(constraint="uq_invoices_tenant_month")
            )
            result = await db.execute(stmt)
            if result.rowcount:
                created += 1
        return created

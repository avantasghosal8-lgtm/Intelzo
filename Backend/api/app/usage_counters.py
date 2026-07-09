"""Redis running usage counters (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
§3 task 3): incremented inline at the same ingest points that already write
`usage_events`/`calls.duration_seconds` (routers/internal.py), so plan-limit
enforcement (app/billing.py, hit from routers/runtime_config.py's hot path)
never touches Postgres to know "how much has this tenant used this month".

Keyed by tenant+month+metric, not accumulated forever — every INCRBYFLOAT
also refreshes a ~62-day TTL (comfortably outlives the calendar month it
covers) instead of a fixed set-once expiry, so there's no separate sweep job
needed to bound Redis memory growth.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from .redis_client import redis

_TTL_SECONDS = 62 * 24 * 60 * 60

METRICS = ("call_minutes", "stt_seconds", "tts_characters")


def current_month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def _key(tenant_id: uuid.UUID | str, month: str, metric: str) -> str:
    return f"usage:{tenant_id}:{month}:{metric}"


async def incr(tenant_id: uuid.UUID | str, metric: str, amount: float, *, month: str | None = None) -> float:
    """Adds `amount` to this tenant/month/metric's running counter, returns
    the new total. A no-op amount (0) still just reads the current value —
    callers don't need to special-case a zero-duration call."""
    month = month or current_month()
    key = _key(tenant_id, month, metric)
    if amount == 0:
        return await get(tenant_id, metric, month=month)
    new_value = await redis.incrbyfloat(key, amount)
    await redis.expire(key, _TTL_SECONDS)
    return new_value


async def get(tenant_id: uuid.UUID | str, metric: str, *, month: str | None = None) -> float:
    month = month or current_month()
    value = await redis.get(_key(tenant_id, month, metric))
    return float(value) if value is not None else 0.0


async def get_all(tenant_id: uuid.UUID | str, *, month: str | None = None) -> dict[str, float]:
    month = month or current_month()
    keys = [_key(tenant_id, month, metric) for metric in METRICS]
    values = await redis.mget(keys)
    return {metric: (float(v) if v is not None else 0.0) for metric, v in zip(METRICS, values)}

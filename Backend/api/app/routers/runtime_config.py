"""GET /runtime-config — the hot path the agent hits at the start of every
call (document/Phases/phase-2-multitenant-backend.md §4). Replaces the
Milestone-A in-memory DEMO_CONFIGS stub (app/demo_data.py, now unused by
this route — kept only as the shape reference / removed once the seed
script exists).

Resolution genuinely can't go through the usual tenant_session/get_db path:
that requires already knowing the tenant, and the whole point of this
endpoint is resolving *which* tenant a `telephony_endpoints.address` belongs
to. Same situation as login (auth.py) — uses the owner role for this one
cross-tenant lookup, same justification.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import select

from .. import billing
from ..db import owner_session
from ..metrics import runtime_config_cache_lookups_total
from ..models import CallFlow, Tenant, TelephonyEndpoint, VoiceConfig
from ..redis_client import redis
from ..tracing import tracer
from intelzo_schemas import ProviderConfig, RuntimeConfig

logger = logging.getLogger("runtime_config")

router = APIRouter(tags=["runtime-config"])

_CACHE_TTL_SECONDS = 60


@router.get("/runtime-config", response_model=RuntimeConfig)
async def get_runtime_config(
    entry_point: str = Query(...), tenant_id: uuid.UUID | None = Query(None)
) -> RuntimeConfig:
    with tracer.start_as_current_span("runtime-config") as span:
        cache_key = f"rc:{entry_point}"
        cached = await redis.get(cache_key)
        cfg = None
        if cached is not None:
            try:
                cfg = RuntimeConfig.model_validate_json(cached)
            except ValidationError:
                # Self-healing: a cache entry this server can't parse (e.g.
                # written by an older build with different serialization —
                # live 2026-07-13: edges cached as "from_" instead of the
                # "from" alias, 500ing every cache-hit call for 60s) must
                # act as a miss and get overwritten, never break calls.
                logger.warning("runtime-config cache entry for %s is unreadable — re-resolving", entry_point)
                cfg = None
        if cfg is not None:
            span.set_attribute("cache", "hit")
            runtime_config_cache_lookups_total.labels(result="hit").inc()
            if tenant_id is not None and cfg.tenant_id != str(tenant_id):
                raise HTTPException(status_code=404, detail="unknown entry_point for this tenant_id")
            # Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3/§4):
            # checked *before* returning a cached config, not only on a cache
            # miss — a tenant crossing the plan's hard limit mid-cache-window
            # must still be blocked on their very next call, not just once this
            # 60s config cache happens to expire. This is its own Redis-only
            # read on the common (cache-hit) path, so it doesn't reintroduce a
            # Postgres round trip to the hot path it's guarding.
            await billing.check_plan_enforcement(cfg.tenant_id)
            return cfg

        span.set_attribute("cache", "miss")
        runtime_config_cache_lookups_total.labels(result="miss").inc()
        cfg = await _resolve(entry_point, tenant_id)
        await billing.check_plan_enforcement(cfg.tenant_id)
        # by_alias is load-bearing: FlowEdge's "from" field is stored as
        # `from_` (Python keyword) with an alias — without by_alias the cache
        # holds "from_", which model_validate_json rejects on the next read
        # (every cache-hit fetch of a workflow flow 500'd, found live
        # 2026-07-13 on real PSTN calls).
        await redis.set(cache_key, cfg.model_dump_json(by_alias=True), ex=_CACHE_TTL_SECONDS)
        return cfg


async def invalidate_runtime_config_cache(entry_point: str) -> None:
    """Called by the CRUD routers on any write that could change a resolved
    config (voice_config/call_flow/endpoint edits, flow publish) — phase-2
    doc §4: "Cached in Redis 60s ... invalidated on any config write.\""""
    await redis.delete(f"rc:{entry_point}")


async def _resolve(entry_point: str, tenant_id: uuid.UUID | None) -> RuntimeConfig:
    async with owner_session() as db:
        result = await db.execute(
            select(TelephonyEndpoint).where(TelephonyEndpoint.address == entry_point)
        )
        endpoint = result.scalar_one_or_none()
        # `tenant_id` is a defense-in-depth check for the callers who already
        # know it (the embed widget: /embed-tokens already resolved the
        # tenant server-side before minting a token for this exact entry_point)
        # — an intentional mismatch there means something is inconsistent,
        # not just "unknown". PSTN callers (the telephony gateway) genuinely
        # don't know the tenant a priori — that's the whole point of
        # `address` being the routing key (phase-4 doc §4) — so they omit it
        # and resolution falls back to `address` alone, which is already
        # enforced globally unique (phase-2 doc §3).
        if (
            endpoint is None
            or endpoint.status != "active"
            or (tenant_id is not None and endpoint.tenant_id != tenant_id)
        ):
            raise HTTPException(status_code=404, detail="unknown entry_point")
        tenant_id = endpoint.tenant_id

        voice_config = await db.get(VoiceConfig, endpoint.voice_config_id)
        call_flow = await db.get(CallFlow, endpoint.call_flow_id)
        if voice_config is None or call_flow is None:
            raise HTTPException(status_code=404, detail="endpoint misconfigured")
        if call_flow.status != "published":
            raise HTTPException(status_code=404, detail="assigned call flow is not published")
        tenant = await db.get(Tenant, tenant_id)

        # `flow` is a raw dict here (call_flow.flow_json, straight off the
        # JSONB column) — RuntimeConfig's `flow: FlowConfig` field is a
        # discriminated union (Phase 3.2), so pydantic dispatches on its
        # `type` key and validates it during this very construction call.
        # No manual field-allowlisting needed anymore (the old
        # `_flow_config_fields` helper silently dropped tools/handoff and
        # would have dropped an entire workflow flow's nodes/edges too).
        flow_json = _with_holiday_notice(
            call_flow.flow_json, tenant.holidays if tenant else {}
        )
        return RuntimeConfig(
            tenant_id=str(tenant_id),
            endpoint_id=str(endpoint.id),
            tenant_name=tenant.name if tenant else "",
            call_flow_id=str(call_flow.id),
            language=voice_config.language,
            stt=ProviderConfig(provider=voice_config.stt_provider, params=voice_config.stt_params),
            llm=ProviderConfig(provider=voice_config.llm_provider, params=voice_config.llm_params),
            tts=ProviderConfig(provider=voice_config.tts_provider, params=voice_config.tts_params),
            flow=flow_json,
        )


_WEEKDAY_NAMES = {
    "mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
    "fri": "Friday", "sat": "Saturday", "sun": "Sunday",
}


def build_holiday_notice(holidays: dict) -> str:
    """Plain-language closure notice appended to a flow's persona/system
    prompt — includes today's date so the model can reason about which
    concrete dates fall on closed weekdays. Empty string when the tenant
    has no holidays configured (prompt byte-identical to before the
    feature). Tenant-level setting injected at resolve time, deliberately
    NOT a RuntimeConfig field — the agent contract stays unchanged."""
    weekly = holidays.get("weekly") or []
    dates = holidays.get("dates") or []
    if not weekly and not dates:
        return ""
    today = datetime.now(UTC)
    parts = []
    if weekly:
        parts.append("every " + " and ".join(_WEEKDAY_NAMES.get(d, d) for d in weekly))
    if dates:
        parts.append("on these specific dates: " + ", ".join(sorted(dates)))
    return (
        f"\n\nHOLIDAYS — today is {today.strftime('%A, %d %B %Y')}. The business is closed "
        + " and also ".join(parts)
        + ". Never book, promise, or suggest a class or appointment on a closed day or "
        "date. If the caller asks for one, tell them warmly that it's a holiday and "
        "offer the nearest open day as an alternative."
    )


def _with_holiday_notice(flow_json: dict, holidays: dict) -> dict:
    notice = build_holiday_notice(holidays or {})
    if not notice:
        return flow_json
    flow_json = dict(flow_json)  # shallow copies — never mutate the ORM row's dict
    if flow_json.get("type") == "workflow":
        settings_json = dict(flow_json.get("settings") or {})
        settings_json["persona_prompt"] = (settings_json.get("persona_prompt") or "") + notice
        flow_json["settings"] = settings_json
    else:
        flow_json["system_prompt"] = (flow_json.get("system_prompt") or "") + notice
    return flow_json

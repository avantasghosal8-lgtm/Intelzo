"""Backend/api — Intelzo control-plane (document/Phases/phase-2-multitenant-backend.md).

Replaces the Milestone-A in-memory stub (app/demo_data.py, no longer wired
in — superseded by scripts/seed.py) with the real domain model: Postgres +
Row-Level Security, JWT auth for portal users, service-token auth for the
agent, and usage-event ingestion.

Note for AI/agent: the /runtime-config query param changed from Milestone
A's `endpoint_id` to `entry_point` (matching phase-2 doc §4's actual design
— the agent doesn't know its own endpoint_id before the call, it knows the
dialed/embedded address) — AI/agent's HTTP client needs updating to match.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .billing import generate_invoices_for_month
from .logging_config import configure_logging
from .middleware import RequestContextMiddleware
from .retention import purge_expired_recordings
from .rollup import rollup_current_month
from .routers import (
    admin,
    admin_auth,
    api_keys,
    audit_log,
    auth,
    billing as billing_router,
    call_flows,
    calls,
    connectors,
    embed_tokens,
    forms,
    internal,
    knowledge_base,
    runtime_config,
    telephony,
    telephony_endpoints,
    tenant,
    usage,
    users,
    voice_configs,
    voices,
)
from .tracing import configure_tracing

configure_logging()
configure_tracing("intelzo-backend-api")

scheduler = AsyncIOScheduler()


async def _generate_invoices_for_previous_month() -> None:
    # Runs on the 1st (phase-5 doc §8 rollout: "Invoice generation job (1st
    # of month)") — by then the previous month is over, so its usage is
    # final. datetime.replace(day=1) - 1 day is the standard way to land on
    # the last day of the *previous* month regardless of month length.
    last_day_of_prev_month = datetime.now(UTC).replace(day=1) - timedelta(days=1)
    await generate_invoices_for_month(last_day_of_prev_month.strftime("%Y-%m"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Nightly at 02:00 — rolls up the *current* month so mid-month numbers
    # in GET /usage (Phase 5) stay reasonably fresh, not just a finalize-at
    # month-end job. On-demand trigger: POST /internal/rollup.
    scheduler.add_job(rollup_current_month, CronTrigger(hour=2, minute=0), id="nightly_rollup")
    # 1st of the month at 03:00 (after the nightly rollup already ran) —
    # on-demand trigger: POST /admin/invoices/generate.
    scheduler.add_job(
        _generate_invoices_for_previous_month, CronTrigger(day=1, hour=3, minute=0), id="monthly_invoices"
    )
    # Daily at 04:00 (after the other two nightly jobs) — on-demand trigger:
    # POST /internal/purge-recordings.
    scheduler.add_job(purge_expired_recordings, CronTrigger(hour=4, minute=0), id="recording_retention")
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="Intelzo Backend API", lifespan=lifespan)

# Phase 3 (document/Phases/phase-3-portal-and-embed.md §4): POST /embed-tokens
# is the *only* route a browser ever calls cross-origin directly — every
# other route is proxied server-side through the portal's Next.js BFF, so no
# cookie/JWT ever crosses a real CORS boundary. allow_credentials=False means
# a wildcard origin here can't expose anything session-scoped; the actual
# security gate is the Origin-vs-tenant-allowlist check inside the handler,
# not this middleware.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["*"],
)
# Phase 6 (document/Phases/phase-6-observability-security-and-scale.md §3/§4):
# request-id/tenant-id log correlation + baseline security response headers.
# Added via add_middleware (not the raw ASGI wrapping style) so it still
# composes correctly with CORSMiddleware above and FastAPI's own exception
# handling — Starlette's middleware stack always runs the last-added
# middleware innermost, so this sits inside CORS, wrapping only the actual
# request handling.
app.add_middleware(RequestContextMiddleware)
FastAPIInstrumentor.instrument_app(app)

app.include_router(auth.router)
app.include_router(runtime_config.router)
app.include_router(voice_configs.router)
app.include_router(call_flows.router)
app.include_router(telephony_endpoints.router)
app.include_router(internal.router)
app.include_router(calls.router)
app.include_router(voices.router)
app.include_router(usage.router)
app.include_router(tenant.router)
app.include_router(users.router)
app.include_router(api_keys.router)
app.include_router(embed_tokens.router)
app.include_router(knowledge_base.router)
app.include_router(forms.router)
app.include_router(connectors.router)
app.include_router(telephony.router)
app.include_router(billing_router.router)
app.include_router(admin_auth.router)
app.include_router(admin.router)
app.include_router(audit_log.router)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

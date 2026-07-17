"""Internal API (document/Phases/phase-2-multitenant-backend.md §4) — the
agent's own calls, not portal traffic. Auth is X-Service-Token, not a user
JWT; tenant_id comes explicitly from the request body (the agent already
resolved it via /runtime-config at call start) rather than a token claim —
see auth.get_service_db's docstring. Phase 7
(document/Phases/phase-7-live-workflow-execution-and-actions.md) added the
agent's three in-call tool seams here: knowledge search, real-time API
lookup, and fire-and-forget action dispatch.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from intelzo_flow_engine import render_template

from .. import auth as auth_lib
from .. import billing, usage_counters
from ..call_analysis import analyze_call
from ..db import service_session
from ..logging_config import call_id_var, tenant_id_var
from ..metrics import active_calls, usage_ingest_lag_seconds
from ..models import Automation, Call, CallAnalysis, CallCapture, CallFlow, Connector, Tenant, Transcript, UsageEvent
from ..plivo_client import start_recording
from ..retention import purge_expired_recordings
from ..settings import settings
from ..rollup import rollup_current_month, rollup_usage_for_month
from ..schemas import (
    InternalActionDispatchIn,
    InternalCallStart,
    InternalCallUpdate,
    InternalKbSearchIn,
    InternalKbSearchOut,
    InternalLookupIn,
    InternalLookupOut,
    TranscriptBatch,
    UsageEventBatch,
)
from .connectors import _dispatch
from .knowledge_base import _search_kb_chunks

logger = logging.getLogger("internal")

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(auth_lib.require_service_token)])

# Phase 3.4 (document/Phases/phase-3.4-connectors-and-actions.md §4): the
# real trigger point for post-call automations — "email me every failed
# call" fires from here, the moment the agent reports a call as finished.
_TERMINAL_STATUSES = {"completed", "failed", "no_answer"}


@router.post("/rollup")
async def trigger_rollup(month: str | None = None) -> dict[str, int | str]:
    """On-demand equivalent of the nightly APScheduler job (phase-2 doc §6
    task 7's "Nightly + on-demand"). month: 'YYYY-MM', defaults to current."""
    tenants_updated = (
        await rollup_usage_for_month(month) if month else await rollup_current_month()
    )
    return {"tenants_updated": tenants_updated}


@router.post("/purge-recordings")
async def trigger_recording_purge() -> dict[str, int]:
    """On-demand equivalent of the daily APScheduler job (app/main.py) —
    same relationship as POST /internal/rollup has to its own scheduled job."""
    deleted = await purge_expired_recordings()
    return {"recordings_deleted": deleted}


@router.post("/calls", status_code=201)
async def start_call(body: InternalCallStart) -> dict[str, str]:
    async with service_session(str(body.tenant_id)) as db:
        call = Call(
            tenant_id=body.tenant_id,
            endpoint_id=body.endpoint_id,
            direction=body.direction,
            livekit_room=body.livekit_room,
            caller_id=body.caller_id,
            callee_id=body.callee_id,
            status="active",
        )
        db.add(call)
        await db.flush()
        call_id = call.id
    active_calls.inc()
    return {"call_id": str(call_id)}


@router.patch("/calls/{call_id}", status_code=204)
async def update_call(call_id: uuid.UUID, body: InternalCallUpdate) -> None:
    tenant_id_var.set(str(body.tenant_id))
    call_id_var.set(str(call_id))
    async with service_session(str(body.tenant_id)) as db:
        call = await _get_call_or_404(db, call_id)
        # captured_variables/call_flow_id (Phase 7 §6c) land in call_captures,
        # not on the Call row itself — excluded from the generic setattr loop
        # below and handled by _ingest_call_capture instead.
        update_fields = body.model_dump(
            exclude={"tenant_id", "captured_variables", "call_flow_id"}, exclude_none=True
        )
        for field, value in update_fields.items():
            setattr(call, field, value)

        # A PSTN call being marked answered is the moment to start recording
        # it — the gateway names its LiveKit rooms "pstn-{plivo_call_uuid}",
        # so the Plivo call UUID is recoverable here without any new plumbing.
        # Plivo hosts the recording and returns its URL synchronously; the
        # recording-url route knows to serve an http(s) value directly
        # (recordings otherwise live in object storage, which this
        # deployment doesn't have yet). Fail-soft: recording trouble must
        # never break the call-lifecycle update itself.
        if (
            "answered_at" in update_fields
            and call.recording_s3_key is None
            and call.livekit_room
            and call.livekit_room.startswith("pstn-")
            and settings.plivo_auth_id
            and settings.plivo_auth_token
        ):
            recording_url = await start_recording(
                auth_id=settings.plivo_auth_id,
                auth_token=settings.plivo_auth_token,
                call_uuid=call.livekit_room.removeprefix("pstn-"),
            )
            if recording_url:
                call.recording_s3_key = recording_url
                logger.info("plivo recording started for call %s", call_id)
            else:
                logger.warning(
                    "plivo recording could not be started for call %s (call_uuid=%s)",
                    call_id,
                    call.livekit_room.removeprefix("pstn-"),
                )
        if call.answered_at and call.ended_at:
            call.duration_seconds = int((call.ended_at - call.answered_at).total_seconds())
            # Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §6
            # task 3): call_minutes has no usage_events row of its own (see
            # rollup.py) — only increment once, on the update that actually
            # sets ended_at, not on every partial update that happens to
            # already have both timestamps set.
            if "ended_at" in update_fields:
                await usage_counters.incr(call.tenant_id, "call_minutes", call.duration_seconds / 60)
                await billing.check_and_notify_usage_threshold(db, call.tenant_id, "call_minutes")

        capture_data: dict[str, Any] | None = None
        if body.captured_variables is not None and body.call_flow_id is not None:
            capture_data = await _ingest_call_capture(
                db, tenant_id=body.tenant_id, call_id=call_id,
                call_flow_id=body.call_flow_id, variables=body.captured_variables,
            )

        if "status" in update_fields and call.status in _TERMINAL_STATUSES:
            # In-process gauge — resets to 0 across a backend restart
            # regardless of how many calls were actually mid-flight, so this
            # is an approximate "right now" signal, not a durable count.
            active_calls.dec()
            # Analysis first, then automations — a sentiment-triggered
            # automation needs the freshly computed analysis to match
            # against, both within this same request.
            analysis = await analyze_call(db, call)
            await _run_automations_for_call(db, call, analysis, capture_data)


@router.post("/calls/{call_id}/transcript-batch", status_code=204)
async def append_transcripts(call_id: uuid.UUID, body: TranscriptBatch) -> None:
    tenant_id_var.set(str(body.tenant_id))
    call_id_var.set(str(call_id))
    async with service_session(str(body.tenant_id)) as db:
        await _get_call_or_404(db, call_id)  # 404s if call_id isn't this tenant's
        for item in body.items:
            db.add(
                Transcript(
                    tenant_id=body.tenant_id,
                    call_id=call_id,
                    seq=item.seq,
                    speaker=item.speaker,
                    text=item.text,
                    language=item.language,
                    started_ms=item.started_ms,
                    ended_ms=item.ended_ms,
                )
            )


@router.post("/usage-events", status_code=204)
async def record_usage_events(body: UsageEventBatch) -> None:
    if not body.events:
        return
    newest_event_at = max(e.occurred_at for e in body.events)
    usage_ingest_lag_seconds.set((datetime.now(UTC) - newest_event_at).total_seconds())
    async with service_session(str(body.tenant_id)) as db:
        # Idempotent on (call_id, provider, metric, occurred_at) — the
        # agent's UsageRecorder is fire-and-retries (phase-2 doc §4), so a
        # retried batch must not double-count usage. RETURNING (rather than
        # just checking rowcount) is what lets the Redis running counters
        # below only count rows that were *actually newly inserted* here —
        # incrementing per input event regardless would double-count a
        # retried batch in Redis even though on_conflict_do_nothing keeps
        # Postgres itself correct.
        stmt = (
            pg_insert(UsageEvent)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "tenant_id": body.tenant_id,
                        "call_id": e.call_id,
                        "provider": e.provider,
                        "metric": e.metric,
                        "quantity": e.quantity,
                        "occurred_at": e.occurred_at,
                    }
                    for e in body.events
                ]
            )
            .on_conflict_do_nothing(constraint="uq_usage_events_idempotency")
            .returning(UsageEvent.metric, UsageEvent.quantity)
        )
        result = await db.execute(stmt)
        newly_inserted_metrics: set[str] = set()
        for metric, quantity in result.all():
            if metric in usage_counters.METRICS:
                await usage_counters.incr(body.tenant_id, metric, float(quantity))
                newly_inserted_metrics.add(metric)
        for metric in newly_inserted_metrics:
            await billing.check_and_notify_usage_threshold(db, body.tenant_id, metric)


@router.post("/kb-search", response_model=InternalKbSearchOut)
async def internal_kb_search(body: InternalKbSearchIn) -> InternalKbSearchOut:
    """Phase 7 §3: the live Knowledge node's real search — `AI/agent`'s
    `BackendKnowledgeSearcher` calls this over the same `BackendClient` it
    already uses for usage/call reporting. Thin wrapper over the one FTS
    query `POST /kb/search` (tenant-JWT) also runs — see
    `knowledge_base._search_kb_chunks`'s docstring."""
    async with service_session(str(body.tenant_id)) as db:
        results = await _search_kb_chunks(
            db, body.tenant_id, query=body.query, collection_ids=body.collections or None, top_k=body.top_k
        )
    return InternalKbSearchOut(snippets=[r.text for r in results])


_LOOKUP_CONNECTOR_TYPES = {"api_lookup", "database"}


@router.post("/actions/lookup", response_model=InternalLookupOut)
async def internal_actions_lookup(body: InternalLookupIn) -> InternalLookupOut:
    """Phase 7 §4, extended Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §4d) to also accept `database` connectors: the live Lookup node's
    real-time request/response call — "do you have a room for 2 on August
    20th?" hitting a tenant's own API or database mid-call. Records a real
    `ActionRun` (`trigger="in_call"`, a value the model has documented as
    valid since Phase 3.4 but that nothing wrote until now) via the same
    `_dispatch` every other connector call goes through. The node's own
    `timeout_seconds` is a hard ceiling `_dispatch` enforces around just
    the adapter's network/DB call (not the surrounding DB writes on our
    own side — see its own docstring for why), on top of whatever timeout
    the connector's own config carries — a slow/failing tenant-configured
    integration must never hang a live call (see the phase doc's
    latency-risk section)."""
    async with service_session(str(body.tenant_id)) as db:
        connector = await db.get(Connector, body.connector_id)
        if connector is None or connector.type not in _LOOKUP_CONNECTOR_TYPES:
            raise HTTPException(status_code=404, detail="lookup-capable connector not found")
        run = await _dispatch(
            db, connector, body.request, trigger="in_call", call_id=body.call_id,
            timeout_seconds=body.timeout_seconds, operation=body.operation,
        )
        return InternalLookupOut(ok=run.status == "sent", response=run.response_summary or {}, error=run.error)


@router.post("/actions/dispatch", status_code=204)
async def internal_actions_dispatch(body: InternalActionDispatchIn) -> None:
    """Phase 7 §5: the live Action node's real, fire-and-forget dispatch
    (SMS/WhatsApp/email — including a `calendar_invite` — webhook, or
    Phase 8's database write query), through the exact same `_dispatch`
    post-call automations already use. Deliberately no response body and
    no error surfaced to the caller — fire-and-forget by design (see
    `ActionDispatcher`'s docstring in `packages/flow-engine`); the dispatch
    outcome is recorded on the `ActionRun` row for operators, not returned
    to the conversation. `operation` (Phase 8) is read out of the node's
    own rendered payload — the Action node's `action` dict is the only
    place a flow author names which saved query/operation to run."""
    async with service_session(str(body.tenant_id)) as db:
        connector = await db.get(Connector, body.connector_id)
        if connector is None:
            raise HTTPException(status_code=404, detail="connector not found")
        operation = body.payload.get("operation")
        await _dispatch(db, connector, body.payload, trigger="in_call", call_id=body.call_id, operation=operation)


def _render_deep(obj: Any, variables: dict[str, Any], *, tenant_name: str, caller_number: str) -> Any:
    if isinstance(obj, str):
        return render_template(obj, variables, tenant_name=tenant_name, caller_number=caller_number)
    if isinstance(obj, dict):
        return {k: _render_deep(v, variables, tenant_name=tenant_name, caller_number=caller_number) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_render_deep(v, variables, tenant_name=tenant_name, caller_number=caller_number) for v in obj]
    return obj


async def _run_automations_for_call(
    db: AsyncSession, call: Call, analysis: CallAnalysis | None, capture_data: dict[str, Any] | None = None
) -> None:
    result = await db.execute(
        select(Automation).where(Automation.tenant_id == call.tenant_id, Automation.enabled.is_(True))
    )
    automations = result.scalars().all()
    if not automations:
        return

    tenant = await db.get(Tenant, call.tenant_id)
    # Phase 7 §6d: captured intake-form fields (name/preferred_days/...) go
    # first so the reserved automation variables below always win a name
    # collision — a flow author could plausibly declare a variable called
    # "sentiment", but the call's own computed sentiment should never be
    # shadowed by it.
    variables: dict[str, Any] = {
        **(capture_data or {}),
        "call_status": call.status,
        "call_summary": analysis.summary if analysis else "",
        "sentiment": analysis.sentiment if analysis else "",
        "goal_reason": analysis.goal_reason or "" if analysis else "",
        # Post-call notification details (2026-07-16): enough context for a
        # "new enquiry" email/SMS to the business without opening the portal.
        "call_outcome": call.outcome or "",
        "call_duration_seconds": call.duration_seconds if call.duration_seconds is not None else "",
        "call_started_at": call.started_at.strftime("%d %b %Y, %I:%M %p UTC") if call.started_at else "",
    }

    for automation in automations:
        wanted_status = automation.trigger_filter.get("status", "any")
        if wanted_status != "any" and wanted_status != call.status:
            continue
        # Phase 3.5: an automation can additionally require a sentiment
        # (only ever matches if analysis actually ran — sarvam_api_key
        # configured, transcript long enough — never a hard requirement).
        wanted_sentiment = automation.trigger_filter.get("sentiment")
        if wanted_sentiment and (analysis is None or analysis.sentiment != wanted_sentiment):
            continue

        connector = await db.get(Connector, automation.connector_id)
        if connector is None or connector.status != "active":
            continue
        payload = _render_deep(
            automation.action_template,
            variables,
            tenant_name=tenant.name if tenant else "",
            caller_number=call.caller_id or "",
        )
        await _dispatch(db, connector, payload, trigger="automation", call_id=call.id)


async def _ingest_call_capture(
    db: AsyncSession, *, tenant_id: uuid.UUID, call_id: uuid.UUID, call_flow_id: uuid.UUID, variables: dict[str, Any]
) -> dict[str, Any]:
    """Phase 7 §6c/§11: re-validates the reported variables against the
    *pinned* flow version's own declared definitions before insert — the
    agent is a service, not the source of truth, so an off-schema value
    (unknown field, off-list select choice) is rejected here even though
    the engine already validated it once on the agent's side. Idempotent
    on `call_id` (INSERT ... ON CONFLICT DO UPDATE) so a retried report
    doesn't 409 or double-insert."""
    call_flow = await db.get(CallFlow, call_flow_id)
    if call_flow is None or call_flow.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="call_flow not found for captured_variables")
    flow_json = call_flow.flow_json
    if flow_json.get("type") != "workflow":
        raise HTTPException(status_code=422, detail="captured_variables requires a workflow-type flow")

    var_defs = {v["name"]: v for v in flow_json.get("variables", [])}
    for name, value in variables.items():
        var = var_defs.get(name)
        if var is None:
            raise HTTPException(status_code=422, detail=f"captured_variables includes undeclared field '{name}'")
        var_type = var.get("type", "string")
        if var_type == "select" and value not in var.get("options", []):
            raise HTTPException(status_code=422, detail=f"'{name}' value '{value}' is not one of its declared options")
        if var_type == "multiselect":
            if not isinstance(value, list) or any(v not in var.get("options", []) for v in value):
                raise HTTPException(status_code=422, detail=f"'{name}' value isn't a valid subset of its options")
        if var_type == "number" and not isinstance(value, (int, float)):
            raise HTTPException(status_code=422, detail=f"'{name}' expects a number")
        if var_type == "boolean" and not isinstance(value, bool):
            raise HTTPException(status_code=422, detail=f"'{name}' expects a boolean")

    stmt = (
        pg_insert(CallCapture)
        .values(id=uuid.uuid4(), tenant_id=tenant_id, call_id=call_id, call_flow_id=call_flow_id, data=variables)
        .on_conflict_do_update(
            index_elements=[CallCapture.call_id], set_={"data": variables, "call_flow_id": call_flow_id}
        )
    )
    await db.execute(stmt)
    return variables


async def _get_call_or_404(db: AsyncSession, call_id: uuid.UUID) -> Call:
    result = await db.execute(select(Call).where(Call.id == call_id))
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    return call

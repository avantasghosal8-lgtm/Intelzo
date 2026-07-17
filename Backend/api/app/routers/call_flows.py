from __future__ import annotations

import codecs
import csv
import io
import json
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from intelzo_flow_engine import Engine, EngineState, validate_workflow
from intelzo_schemas import FlowConfig, WorkflowFlowConfig

from .. import auth as auth_lib
from ..anthropic_llm import AnthropicLLM
from ..models import CallCapture, CallFlow, Connector, Tenant, TelephonyEndpoint, VoiceConfig
from ..redis_client import redis
from ..sarvam_llm import SarvamLLM
from ..schemas import (
    CallFlowIn,
    CallFlowOut,
    FlowSimulateIn,
    FlowSimulateOut,
    FlowValidateIn,
    FlowValidateOut,
    FlowValidationIssueOut,
)
from ..settings import settings
from .connectors import _dispatch
from .knowledge_base import _search_kb_chunks
from .runtime_config import _with_holiday_notice, invalidate_runtime_config_cache

router = APIRouter(prefix="/call-flows", tags=["call-flows"])

_SIMULATE_SESSION_TTL_SECONDS = 1800
_flow_config_adapter: TypeAdapter = TypeAdapter(FlowConfig)


class _SimulateKnowledgeSearcher:
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §3): the simulator's `KnowledgeSearcher` — calls the exact same
    in-process `_search_kb_chunks` helper `POST /kb/search` and
    `POST /internal/kb-search` both use, so a tenant's text-simulator
    preview and a live call see identical grounding for the same query."""

    def __init__(self, db: AsyncSession, tenant_id: uuid.UUID) -> None:
        self._db = db
        self._tenant_id = tenant_id

    async def search(self, *, collections: list[str], query: str) -> list[str]:
        collection_ids = [uuid.UUID(c) for c in collections] if collections else None
        results = await _search_kb_chunks(
            self._db, self._tenant_id, query=query, collection_ids=collection_ids, top_k=5
        )
        return [r.text for r in results]


_LOOKUP_CONNECTOR_TYPES = {"api_lookup", "database"}


class _SimulateLookupExecutor:
    """Phase 7 §4, extended Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §4d) to also accept `database` connectors: the simulator's
    `LookupExecutor` — dispatches through the same `_dispatch`/adapter a
    live call uses (recorded as a real `ActionRun`, `trigger="test"`), so
    previewing a flow with a Lookup node actually calls the tenant's
    configured API/database rather than faking a response. Deliberately
    in-process (no HTTP hop to itself) since this runs inside Backend/api
    already."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def call(self, *, connector_id: str, operation: str = "default", request: dict, timeout_seconds: float) -> dict:
        connector = await self._db.get(Connector, uuid.UUID(connector_id))
        if connector is None or connector.type not in _LOOKUP_CONNECTOR_TYPES:
            raise ValueError(f"connector '{connector_id}' not found or not a lookup-capable connector")
        run = await _dispatch(
            self._db, connector, request, trigger="test", call_id=None, timeout_seconds=timeout_seconds,
            operation=operation,
        )
        if run.status != "sent":
            raise RuntimeError(run.error or "lookup failed")
        return run.response_summary or {}


@router.get("", response_model=list[CallFlowOut])
async def list_call_flows(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[CallFlow]:
    result = await db.execute(select(CallFlow).where(CallFlow.tenant_id == uuid.UUID(user.tenant_id)))
    return list(result.scalars().all())


@router.post("/validate", response_model=FlowValidateOut)
async def validate_call_flow(
    body: FlowValidateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
) -> FlowValidateOut:
    """Live editor feedback while a tenant edits a flow in Studio (called on
    debounce) — never persists anything. Also the exact check `publish`
    re-runs as its gate, so "Publish" being enabled here means it will
    actually succeed."""
    issues: list[FlowValidationIssueOut] = []
    try:
        flow = _flow_config_adapter.validate_python(body.flow_json)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"])
            issues.append(FlowValidationIssueOut(code="schema_error", message=f"{loc}: {err['msg']}"))
        return FlowValidateOut(valid=False, issues=issues)

    if isinstance(flow, WorkflowFlowConfig):
        for issue in validate_workflow(flow):
            issues.append(FlowValidationIssueOut(code=issue.code, message=issue.message, node_id=issue.node_id))

    return FlowValidateOut(valid=len(issues) == 0, issues=issues)


@router.get("/{call_flow_id}", response_model=CallFlowOut)
async def get_call_flow(
    call_flow_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallFlow:
    cf = await _get_or_404(db, call_flow_id, user)
    return cf


@router.post("", response_model=CallFlowOut, status_code=201)
async def create_call_flow(
    body: CallFlowIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallFlow:
    _validate_flow_shape(body.flow_json)
    new_id = uuid.uuid4()
    cf = CallFlow(
        id=new_id,
        tenant_id=uuid.UUID(user.tenant_id),
        name=body.name,
        flow_json=body.flow_json,
        # A brand-new flow starts its own lineage — "new draft" (below) is
        # what joins an existing one.
        flow_group_id=new_id,
        version=1,
        status="draft",
        extraction_form_id=body.extraction_form_id,
    )
    db.add(cf)
    await db.flush()
    await db.refresh(cf)
    return cf


@router.patch("/{call_flow_id}", response_model=CallFlowOut)
async def update_call_flow(
    call_flow_id: uuid.UUID,
    body: CallFlowIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallFlow:
    cf = await _get_or_404(db, call_flow_id, user)
    if cf.status == "published":
        raise HTTPException(
            status_code=409, detail="cannot edit a published flow — create a new version"
        )
    _validate_flow_shape(body.flow_json)
    cf.name = body.name
    cf.flow_json = body.flow_json
    cf.extraction_form_id = body.extraction_form_id
    await db.flush()
    await db.refresh(cf)
    return cf


@router.post("/{call_flow_id}/publish", response_model=CallFlowOut)
async def publish_call_flow(
    call_flow_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallFlow:
    cf = await _get_or_404(db, call_flow_id, user)

    if cf.flow_json.get("type") == "workflow":
        flow = WorkflowFlowConfig.model_validate(cf.flow_json)
        issues = validate_workflow(flow)
        if issues:
            raise HTTPException(
                status_code=422,
                detail=f"cannot publish: {len(issues)} validation issue(s) — fix them first",
            )

    # Publishing is per *lineage* (flow_group_id), not tenant-wide (Phase 3.2
    # doc §5) — a tenant can have several independently-published flows live
    # at once. Publishing v3 of one lineage archives only prior published
    # versions *of that lineage* and repoints any endpoint still pointing at
    # an older version onto the new head, so assigning an endpoint to a
    # lineage once and then publishing new versions "just works".
    result = await db.execute(
        select(CallFlow).where(
            CallFlow.tenant_id == uuid.UUID(user.tenant_id),
            CallFlow.flow_group_id == cf.flow_group_id,
            CallFlow.status == "published",
            CallFlow.id != call_flow_id,
        )
    )
    superseded = result.scalars().all()
    superseded_ids = [f.id for f in superseded]
    for other in superseded:
        other.status = "archived"
    cf.status = "published"
    await db.flush()

    endpoints_result = await db.execute(
        select(TelephonyEndpoint).where(
            TelephonyEndpoint.tenant_id == uuid.UUID(user.tenant_id),
            TelephonyEndpoint.call_flow_id.in_([*superseded_ids, call_flow_id]),
        )
    )
    for ep in endpoints_result.scalars().all():
        if ep.call_flow_id != call_flow_id:
            ep.call_flow_id = call_flow_id
        if ep.status == "active":
            await invalidate_runtime_config_cache(ep.address)

    await db.flush()
    await db.refresh(cf)
    return cf


@router.post("/{call_flow_id}/new-draft", response_model=CallFlowOut, status_code=201)
async def new_draft_call_flow(
    call_flow_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallFlow:
    """Clone into a new draft version within the same lineage
    (`flow_group_id`) — publishing this later will supersede `source`
    (and any sibling of the same lineage), not archive unrelated flows."""
    source = await _get_or_404(db, call_flow_id, user)
    max_version = (
        await db.execute(
            select(func.max(CallFlow.version)).where(
                CallFlow.tenant_id == uuid.UUID(user.tenant_id),
                CallFlow.flow_group_id == source.flow_group_id,
            )
        )
    ).scalar_one()
    draft = CallFlow(
        tenant_id=uuid.UUID(user.tenant_id),
        name=source.name,
        flow_json=source.flow_json,
        flow_group_id=source.flow_group_id,
        version=(max_version or 0) + 1,
        status="draft",
        extraction_form_id=source.extraction_form_id,
    )
    db.add(draft)
    await db.flush()
    await db.refresh(draft)
    return draft


@router.post("/{call_flow_id}/simulate", response_model=FlowSimulateOut)
async def simulate_call_flow(
    call_flow_id: uuid.UUID,
    body: FlowSimulateIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> FlowSimulateOut:
    """Text-only "test in chat" for workflow flows (Phase 3.2 doc §4's
    "Simulator drawer") — proves a flow works end-to-end without any voice
    infra. Session state round-trips through Redis (TTL 30 min) between HTTP
    turns, keyed by a server-issued session_id, not the flow's own id (a
    tenant could simulate several concurrent sessions against one flow)."""
    cf = await _get_or_404(db, call_flow_id, user)
    if cf.flow_json.get("type") != "workflow":
        raise HTTPException(status_code=400, detail="simulate is only available for workflow-type flows")

    # The simulator runs whichever LLM the tenant's default voice config
    # names, so a portal preview matches what a live call would use —
    # falling back to Sarvam (the original hardcoded choice) when no
    # default voice config exists or its provider has no simulator client.
    default_vc = (
        (
            await db.execute(
                select(VoiceConfig).where(
                    VoiceConfig.tenant_id == uuid.UUID(user.tenant_id), VoiceConfig.is_default.is_(True)
                )
            )
        )
        .scalars()
        .first()
    )
    if default_vc is not None and default_vc.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise HTTPException(status_code=501, detail="Anthropic LLM is not configured for this deployment")
        llm_params = default_vc.llm_params or {}
        llm_client = AnthropicLLM(
            model=llm_params.get("model", "claude-haiku-4-5"),
            temperature=llm_params.get("temperature", 0.4),
        )
    else:
        if not settings.sarvam_api_key:
            raise HTTPException(status_code=501, detail="Sarvam LLM is not configured for this deployment")
        llm_client = SarvamLLM()

    tenant = await db.get(Tenant, uuid.UUID(user.tenant_id))
    # Same holiday-notice injection the live resolver applies — the
    # simulator's whole promise is that a portal preview matches a call.
    flow = WorkflowFlowConfig.model_validate(
        _with_holiday_notice(cf.flow_json, tenant.holidays if tenant else {})
    )
    engine = Engine(
        flow,
        llm_client,
        tenant_name=tenant.name if tenant else "",
        knowledge_searcher=_SimulateKnowledgeSearcher(db, uuid.UUID(user.tenant_id)),
        lookup_executor=_SimulateLookupExecutor(db),
        # Action nodes stay dry-run in the simulator, deliberately — a
        # tenant testing a flow in the portal shouldn't risk sending a real
        # SMS/email/webhook; live dispatch is AI/agent's path only (Phase 7
        # §5). Knowledge/Lookup are both read-only-by-convention, so wiring
        # them for real here is what makes the preview trustworthy: what a
        # tenant sees in the simulator is what a caller will actually get.
    )

    if body.session_id:
        session_key = f"sim:{body.session_id}"
        cached = await redis.get(session_key)
        if cached is None:
            raise HTTPException(status_code=404, detail="simulation session expired or not found")
        session_data = json.loads(cached)
        if session_data["tenant_id"] != user.tenant_id or session_data["call_flow_id"] != str(call_flow_id):
            raise HTTPException(status_code=404, detail="simulation session does not match this flow")
        if body.message is None:
            raise HTTPException(status_code=422, detail="message is required to continue a simulation")
        state = EngineState.from_dict(session_data["state"])
        try:
            result = await engine.step(state, body.message)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        session_id = body.session_id
    else:
        result = await engine.start()
        session_id = secrets.token_urlsafe(16)

    await redis.set(
        f"sim:{session_id}",
        json.dumps(
            {
                "tenant_id": user.tenant_id,
                "call_flow_id": str(call_flow_id),
                "state": result.state.to_dict(),
            }
        ),
        ex=_SIMULATE_SESSION_TTL_SECONDS,
    )

    return FlowSimulateOut(
        session_id=session_id,
        reply=result.reply,
        current_node=result.state.current_node,
        variables=result.state.variables,
        done=result.state.done,
        trace=result.trace,
    )


@router.get("/{call_flow_id}/captures/export.csv")
async def export_call_flow_captures_csv(
    call_flow_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Response:
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §6d): per-flow-*version* export, not per-lineage — the form-builder
    export model (one export per form so the column set is stable).
    Aggregating across every published version of a flow's lineage would
    reintroduce the exact instability this avoids: a tenant may have added
    or renamed fields between versions, so there's no single stable column
    set across them. Multiselect values are joined with ";" (not ",",
    which collides with the CSV delimiter itself)."""
    cf = await _get_or_404(db, call_flow_id, user)
    if cf.flow_json.get("type") != "workflow":
        raise HTTPException(status_code=400, detail="captures export is only available for workflow-type flows")

    variables = cf.flow_json.get("variables", [])
    var_names = [v["name"] for v in variables]

    result = await db.execute(
        select(CallCapture)
        .where(CallCapture.call_flow_id == call_flow_id, CallCapture.tenant_id == uuid.UUID(user.tenant_id))
        .order_by(CallCapture.created_at.desc())
        .limit(10_000)
    )
    captures = result.scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["call_id", "created_at", *var_names])
    for c in captures:
        row = [str(c.call_id), c.created_at.isoformat() if c.created_at else ""]
        for name in var_names:
            value = c.data.get(name)
            row.append("; ".join(str(v) for v in value) if isinstance(value, list) else ("" if value is None else str(value)))
        writer.writerow(row)

    return Response(
        content=codecs.BOM_UTF8 + buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="intelzo-captures-{call_flow_id}.csv"'},
    )


def _validate_flow_shape(flow_json: dict) -> None:
    try:
        _flow_config_adapter.validate_python(flow_json)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=f"flow_json failed validation: {exc}") from exc


async def _get_or_404(db: AsyncSession, call_flow_id: uuid.UUID, user: auth_lib.TokenClaims) -> CallFlow:
    result = await db.execute(
        select(CallFlow).where(
            CallFlow.id == call_flow_id, CallFlow.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    cf = result.scalar_one_or_none()
    if cf is None:
        raise HTTPException(status_code=404, detail="call flow not found")
    return cf

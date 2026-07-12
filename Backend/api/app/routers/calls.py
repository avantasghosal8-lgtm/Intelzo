"""Portal-facing calls API (document/Phases/phase-3-portal-and-embed.md §3/§4)
— the tenant-facing read side of the `Call`/`Transcript` rows that
`routers/internal.py` writes on the agent's behalf. This was actually
overdue Phase 2 scope (that doc's §4 already promised a calls API that
never got built), not new Phase 3 scope creep.
"""

from __future__ import annotations

import codecs
import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..call_analysis import analyze_call
from ..fts import or_tsquery
from ..models import Call, CallAnalysis, CallCapture, CallFlow, Transcript
from ..object_storage import get_s3_client, is_configured
from ..schemas import (
    CallAnalysisOut,
    CallCaptureOut,
    CallListItemOut,
    CallOut,
    PaginatedCalls,
    RecordingUrlOut,
    TranscriptItemOut,
)
from ..settings import settings

router = APIRouter(prefix="/calls", tags=["calls"])

_SORT_COLUMNS = {
    "started_at": Call.started_at,
    "duration_seconds": Call.duration_seconds,
    "status": Call.status,
    "direction": Call.direction,
}


def _build_conditions(
    user: auth_lib.TokenClaims,
    from_: datetime | None,
    to: datetime | None,
    status: str | None,
    q: str | None,
    transcript_q: str | None = None,
) -> list:
    conditions = [Call.tenant_id == uuid.UUID(user.tenant_id)]
    if from_ is not None:
        conditions.append(Call.started_at >= from_)
    if to is not None:
        conditions.append(Call.started_at <= to)
    if status is not None:
        conditions.append(Call.status == status)
    if q:
        like = f"%{q}%"
        conditions.append(or_(Call.caller_id.ilike(like), Call.callee_id.ilike(like)))
    if transcript_q:
        # Phase 3.5: separate from `q` (caller/callee substring, Phase 3.1)
        # rather than overloading it — different semantics, and changing an
        # already-shipped param's behavior isn't worth the ambiguity.
        matching_call_ids = select(Transcript.call_id).where(
            Transcript.tenant_id == uuid.UUID(user.tenant_id),
            Transcript.tsv.op("@@")(or_tsquery(transcript_q)),
        )
        conditions.append(Call.id.in_(matching_call_ids))
    return conditions


def _order_by(sort: str):
    descending = sort.startswith("-")
    column = _SORT_COLUMNS.get(sort.lstrip("-"))
    if column is None:
        raise HTTPException(
            status_code=422,
            detail=f"invalid sort field; allowed: {', '.join(sorted(_SORT_COLUMNS))}",
        )
    return column.desc().nulls_last() if descending else column.asc().nulls_last()


@router.get("", response_model=PaginatedCalls)
async def list_calls(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None, max_length=100),
    transcript_q: str | None = Query(None, max_length=200),
    sort: str = Query("-started_at"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> PaginatedCalls:
    conditions = _build_conditions(user, from_, to, status, q, transcript_q)
    order = _order_by(sort)

    total = (
        await db.execute(select(func.count()).select_from(Call).where(*conditions))
    ).scalar_one()
    result = await db.execute(
        select(Call, CallAnalysis.sentiment, CallAnalysis.goal_achieved)
        .outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
        .where(*conditions)
        # Stable secondary key so equal-valued rows don't shuffle across pages.
        .order_by(order, Call.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [
        CallListItemOut.model_validate(call, from_attributes=True).model_copy(
            update={"sentiment": sentiment, "goal_achieved": goal_achieved}
        )
        for call, sentiment, goal_achieved in result.all()
    ]
    return PaginatedCalls(items=items, total=total, page=page, page_size=page_size)


# NOTE: declared before "/{call_id}" so "export.csv" isn't parsed as a UUID.
@router.get("/export.csv")
async def export_calls_csv(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None, max_length=100),
    transcript_q: str | None = Query(None, max_length=200),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Response:
    conditions = _build_conditions(user, from_, to, status, q, transcript_q)
    result = await db.execute(
        select(Call).where(*conditions).order_by(Call.started_at.desc()).limit(10_000)
    )
    calls = result.scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "id",
            "started_at",
            "answered_at",
            "ended_at",
            "direction",
            "status",
            "caller_id",
            "callee_id",
            "duration_seconds",
            "endpoint_id",
        ]
    )
    for c in calls:
        writer.writerow(
            [
                c.id,
                c.started_at.isoformat() if c.started_at else "",
                c.answered_at.isoformat() if c.answered_at else "",
                c.ended_at.isoformat() if c.ended_at else "",
                c.direction,
                c.status,
                c.caller_id or "",
                c.callee_id or "",
                c.duration_seconds if c.duration_seconds is not None else "",
                c.endpoint_id,
            ]
        )
    # UTF-8 BOM so Excel detects the encoding instead of mangling it.
    return Response(
        content=codecs.BOM_UTF8 + buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="intelzo-calls.csv"'},
    )


@router.get("/{call_id}", response_model=CallOut)
async def get_call(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallOut:
    call = await _get_call_or_404(db, call_id, user)
    return _to_call_out(call)


@router.get("/{call_id}/transcript", response_model=list[TranscriptItemOut])
async def get_transcript(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[Transcript]:
    await _get_call_or_404(db, call_id, user)
    result = await db.execute(
        select(Transcript)
        .where(Transcript.call_id == call_id, Transcript.tenant_id == uuid.UUID(user.tenant_id))
        .order_by(Transcript.seq)
    )
    return list(result.scalars().all())


@router.get("/{call_id}/capture", response_model=CallCaptureOut)
async def get_call_capture(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallCaptureOut:
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §6d): the call detail page's "Captured details" card — `data` alongside
    the *pinned* flow version's own variable definitions (not the flow's
    current, possibly since-edited definitions), so a tenant who changed
    their form yesterday still sees today's old captures rendered
    correctly against the form as it was when they were taken."""
    await _get_call_or_404(db, call_id, user)
    result = await db.execute(
        select(CallCapture).where(
            CallCapture.call_id == call_id, CallCapture.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    capture = result.scalar_one_or_none()
    if capture is None:
        raise HTTPException(status_code=404, detail="no captured details for this call")
    call_flow = await db.get(CallFlow, capture.call_flow_id)
    variable_defs = call_flow.flow_json.get("variables", []) if call_flow else []
    return CallCaptureOut(
        call_id=capture.call_id,
        call_flow_id=capture.call_flow_id,
        data=capture.data,
        variable_defs=variable_defs,
        created_at=capture.created_at,
    )


@router.get("/{call_id}/recording-url", response_model=RecordingUrlOut)
async def get_recording_url(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> RecordingUrlOut:
    call = await _get_call_or_404(db, call_id, user)
    # Plivo-hosted recordings (routers/internal.py starts them on answer)
    # store the provider's own https URL in recording_s3_key — serve it
    # as-is, no object storage needed.
    if call.recording_s3_key and call.recording_s3_key.startswith("http"):
        return RecordingUrlOut(url=call.recording_s3_key)
    if not is_configured():
        # Honest stub (document/Phases/phase-3-portal-and-embed.md decision):
        # no object storage exists yet (self-hosted, deferred by the user) —
        # never fabricate a URL. Activates automatically once configured.
        raise HTTPException(status_code=501, detail="recording storage not configured")
    if call.recording_s3_key is None:
        raise HTTPException(status_code=404, detail="no recording for this call")

    client = get_s3_client()
    url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.object_storage_bucket, "Key": call.recording_s3_key},
        ExpiresIn=60,
    )
    return RecordingUrlOut(url=url)


@router.get("/{call_id}/analysis", response_model=CallAnalysisOut)
async def get_call_analysis(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallAnalysis:
    await _get_call_or_404(db, call_id, user)
    result = await db.execute(
        select(CallAnalysis).where(
            CallAnalysis.call_id == call_id, CallAnalysis.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    analysis = result.scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status_code=404, detail="no analysis for this call yet")
    return analysis


@router.post("/{call_id}/reanalyze", response_model=CallAnalysisOut)
async def reanalyze_call(
    call_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> CallAnalysis:
    """Re-runs analysis on demand — for retrying after a transient LLM
    failure, or after upgrading the analysis prompt (`prompt_version`)."""
    call = await _get_call_or_404(db, call_id, user)
    if not settings.sarvam_api_key:
        raise HTTPException(status_code=501, detail="Sarvam LLM is not configured for this deployment")
    analysis = await analyze_call(db, call)
    if analysis is None:
        raise HTTPException(
            status_code=422,
            detail="couldn't analyze this call — too short, no transcript, or the model didn't return valid JSON",
        )
    return analysis


def _to_call_out(call: Call) -> CallOut:
    return CallOut(
        id=call.id,
        endpoint_id=call.endpoint_id,
        direction=call.direction,
        caller_id=call.caller_id,
        callee_id=call.callee_id,
        started_at=call.started_at,
        answered_at=call.answered_at,
        ended_at=call.ended_at,
        duration_seconds=call.duration_seconds,
        status=call.status,
        outcome=call.outcome,
        has_recording=call.recording_s3_key is not None,
    )


async def _get_call_or_404(db: AsyncSession, call_id: uuid.UUID, user: auth_lib.TokenClaims) -> Call:
    result = await db.execute(
        select(Call).where(Call.id == call_id, Call.tenant_id == uuid.UUID(user.tenant_id))
    )
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    return call

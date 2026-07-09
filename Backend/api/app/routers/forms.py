"""Forms (Phase 8, document/Phases/phase-8-integration-studio-and-forms.md
§5): a standalone, reusable typed field list a tenant builds once and
attaches to any flow, instead of the Phase 7 intake-form fields living only
inside a single flow's own settings dialog. See `models.Form`'s docstring
for why this deliberately isn't threaded through RuntimeConfig/the engine.
"""

from __future__ import annotations

import codecs
import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..models import CallCapture, Form
from ..schemas import FormIn, FormOut

router = APIRouter(prefix="/forms", tags=["forms"])


@router.get("", response_model=list[FormOut])
async def list_forms(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[Form]:
    result = await db.execute(
        select(Form).where(Form.tenant_id == uuid.UUID(user.tenant_id)).order_by(Form.created_at)
    )
    return list(result.scalars().all())


@router.post("", response_model=FormOut, status_code=201)
async def create_form(
    body: FormIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Form:
    form = Form(
        tenant_id=uuid.UUID(user.tenant_id),
        name=body.name,
        description=body.description,
        fields=[f.model_dump() for f in body.fields],
    )
    db.add(form)
    await db.flush()
    await db.refresh(form)
    return form


@router.get("/{form_id}", response_model=FormOut)
async def get_form(
    form_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Form:
    return await _get_or_404(db, form_id, user)


@router.patch("/{form_id}", response_model=FormOut)
async def update_form(
    form_id: uuid.UUID,
    body: FormIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Form:
    form = await _get_or_404(db, form_id, user)
    form.name = body.name
    form.description = body.description
    form.fields = [f.model_dump() for f in body.fields]
    await db.flush()
    await db.refresh(form)
    return form


@router.delete("/{form_id}", status_code=204)
async def delete_form(
    form_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    form = await _get_or_404(db, form_id, user)
    try:
        await db.delete(form)
        await db.flush()
    except IntegrityError as e:
        raise HTTPException(
            status_code=409,
            detail="form is still referenced by a flow's post-call extraction settings or by captured data",
        ) from e


@router.get("/{form_id}/captures/export.csv")
async def export_form_captures_csv(
    form_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Response:
    """Mirrors `call_flows.export_call_flow_captures_csv`'s exact shape
    (same column-set-stability reasoning, same ";"-joined multiselect
    convention) for captures grouped by form instead of by flow version —
    the natural view once a form is reused across multiple flows."""
    form = await _get_or_404(db, form_id, user)
    field_names = [f.get("name") for f in form.fields]

    result = await db.execute(
        select(CallCapture)
        .where(CallCapture.form_id == form_id, CallCapture.tenant_id == uuid.UUID(user.tenant_id))
        .order_by(desc(CallCapture.created_at))
        .limit(10_000)
    )
    captures = result.scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["call_id", "source", "created_at", *field_names])
    for c in captures:
        row = [str(c.call_id), c.source, c.created_at.isoformat() if c.created_at else ""]
        for name in field_names:
            value = c.data.get(name)
            row.append("; ".join(str(v) for v in value) if isinstance(value, list) else ("" if value is None else str(value)))
        writer.writerow(row)

    return Response(
        content=codecs.BOM_UTF8 + buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="intelzo-form-captures-{form_id}.csv"'},
    )


@router.get("/{form_id}/captures/count")
async def count_form_captures(
    form_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> dict[str, int]:
    await _get_or_404(db, form_id, user)
    count = await db.scalar(
        select(func.count()).select_from(CallCapture).where(
            CallCapture.form_id == form_id, CallCapture.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    return {"count": int(count or 0)}


async def _get_or_404(db: AsyncSession, form_id: uuid.UUID, user: auth_lib.TokenClaims) -> Form:
    result = await db.execute(select(Form).where(Form.id == form_id, Form.tenant_id == uuid.UUID(user.tenant_id)))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    return form

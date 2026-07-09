"""Platform-admin routes (Phase 5 §3a/§6): plan catalog CRUD, tenant listing
+ manual plan assignment, margin report, invoice listing/generation. Every
route here is gated by `require_platform_admin`, not a tenant JWT, and reads
through `get_admin_db` (owner-role, cross-tenant) rather than `get_db` — this
router has no concept of "the caller's own tenant" at all, by design.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from .. import billing
from ..audit import record_audit_event
from ..models import Invoice, Plan, Tenant
from ..schemas import (
    AdminTenantOut,
    AssignPlanIn,
    InvoiceOut,
    InvoiceStatusUpdateIn,
    MarginReportOut,
    MarginRowOut,
    PlanCatalogIn,
    PlanCatalogOut,
    PlanCatalogUpdateIn,
    SubscriptionOut,
)

# draft -> issued -> paid, one step at a time — a finance workflow action,
# not a free-form status field (phase-5 doc §6 task 6: "no payment gateway
# writes paid_at yet, that's a finance/ops action").
_VALID_INVOICE_TRANSITIONS = {"draft": "issued", "issued": "paid"}

router = APIRouter(prefix="/admin", tags=["platform-admin"], dependencies=[Depends(auth_lib.require_platform_admin)])


@router.get("/plans", response_model=list[PlanCatalogOut])
async def list_plans(db: AsyncSession = Depends(auth_lib.get_admin_db)) -> list[Plan]:
    result = await db.execute(select(Plan).order_by(Plan.price_inr_month))
    return list(result.scalars().all())


@router.post("/plans", response_model=PlanCatalogOut, status_code=201)
async def create_plan(body: PlanCatalogIn, db: AsyncSession = Depends(auth_lib.get_admin_db)) -> Plan:
    plan = Plan(
        name=body.name,
        price_inr_month=body.price_inr_month,
        included_call_minutes=body.included_call_minutes,
        included_tts_chars=body.included_tts_chars,
        included_stt_seconds=body.included_stt_seconds,
        overage_policy=body.overage_policy,
        is_active=True,
    )
    db.add(plan)
    await db.flush()
    await db.refresh(plan)
    return plan


@router.patch("/plans/{plan_id}", response_model=PlanCatalogOut)
async def update_plan(
    plan_id: uuid.UUID, body: PlanCatalogUpdateIn, db: AsyncSession = Depends(auth_lib.get_admin_db)
) -> Plan:
    plan = await db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="plan not found")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(plan, field, value)
    await db.flush()
    await db.refresh(plan)
    # Every tenant currently on this plan has its cached limits invalidated —
    # an edited included_call_minutes/overage_policy must take effect on
    # those tenants' very next call, not linger for up to 5 more minutes.
    tenants = (await db.execute(select(Tenant.id).where(Tenant.plan_id == plan_id))).scalars().all()
    for tenant_id in tenants:
        await billing.invalidate_plan_cache(tenant_id)
    return plan


@router.get("/tenants", response_model=list[AdminTenantOut])
async def list_tenants(db: AsyncSession = Depends(auth_lib.get_admin_db)) -> list[AdminTenantOut]:
    result = await db.execute(select(Tenant).order_by(Tenant.created_at))
    tenants = result.scalars().all()
    plan_ids = {t.plan_id for t in tenants if t.plan_id}
    plans_by_id = (
        {p.id: p for p in (await db.execute(select(Plan).where(Plan.id.in_(plan_ids)))).scalars().all()}
        if plan_ids
        else {}
    )
    return [
        AdminTenantOut(
            id=t.id,
            name=t.name,
            slug=t.slug,
            status=t.status,
            plan_id=t.plan_id,
            plan_name=plans_by_id[t.plan_id].name if t.plan_id in plans_by_id else None,
            created_at=t.created_at,
        )
        for t in tenants
    ]


@router.post("/tenants/{tenant_id}/plan", response_model=SubscriptionOut)
async def assign_tenant_plan(
    tenant_id: uuid.UUID,
    body: AssignPlanIn,
    admin: auth_lib.PlatformAdminClaims = Depends(auth_lib.require_platform_admin),
    db: AsyncSession = Depends(auth_lib.get_admin_db),
) -> SubscriptionOut:
    subscription = await billing.assign_plan(db, tenant_id, body.plan_id, source="manual", actor=admin.sub)
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_type="platform_admin",
        actor_id=admin.sub,
        action="tenant.plan_assigned",
        target_type="tenant",
        target_id=str(tenant_id),
        metadata={"plan_id": str(body.plan_id)},
    )
    return SubscriptionOut.model_validate(subscription)


@router.get("/margin", response_model=MarginReportOut)
async def margin_report(month: str | None = None) -> MarginReportOut:
    month = month or datetime.now(UTC).strftime("%Y-%m")
    rows = await billing.compute_margin_report(month)
    return MarginReportOut(month=month, rows=[MarginRowOut(**row) for row in rows])


# Declared before "/invoices/{invoice_id}" so "export.csv" isn't parsed as a
# UUID (same ordering gotcha as routers/calls.py's own export.csv route).
@router.get("/invoices/export.csv")
async def export_invoices_csv(
    month: str | None = None, db: AsyncSession = Depends(auth_lib.get_admin_db)
) -> Response:
    conditions = []
    if month:
        conditions.append(Invoice.month == month)
    result = await db.execute(select(Invoice).where(*conditions).order_by(Invoice.month.desc()))
    invoices = result.scalars().all()

    tenant_ids = {inv.tenant_id for inv in invoices}
    tenants_by_id = (
        {t.id: t for t in (await db.execute(select(Tenant).where(Tenant.id.in_(tenant_ids)))).scalars().all()}
        if tenant_ids
        else {}
    )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "id", "tenant_id", "tenant_name", "month", "plan_amount_inr", "overage_amount_inr",
            "status", "issued_at", "paid_at", "created_at",
        ]
    )
    for inv in invoices:
        tenant = tenants_by_id.get(inv.tenant_id)
        writer.writerow(
            [
                str(inv.id),
                str(inv.tenant_id),
                tenant.name if tenant else "",
                inv.month,
                inv.plan_amount_inr,
                inv.overage_amount_inr,
                inv.status,
                inv.issued_at.isoformat() if inv.issued_at else "",
                inv.paid_at.isoformat() if inv.paid_at else "",
                inv.created_at.isoformat(),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=invoices.csv"},
    )


@router.get("/invoices", response_model=list[InvoiceOut])
async def list_invoices(
    month: str | None = None, tenant_id: uuid.UUID | None = None, db: AsyncSession = Depends(auth_lib.get_admin_db)
) -> list[Invoice]:
    conditions = []
    if month:
        conditions.append(Invoice.month == month)
    if tenant_id:
        conditions.append(Invoice.tenant_id == tenant_id)
    result = await db.execute(select(Invoice).where(*conditions).order_by(Invoice.month.desc()))
    return list(result.scalars().all())


@router.patch("/invoices/{invoice_id}", response_model=InvoiceOut)
async def update_invoice_status(
    invoice_id: uuid.UUID,
    body: InvoiceStatusUpdateIn,
    admin: auth_lib.PlatformAdminClaims = Depends(auth_lib.require_platform_admin),
    db: AsyncSession = Depends(auth_lib.get_admin_db),
) -> Invoice:
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="invoice not found")
    if _VALID_INVOICE_TRANSITIONS.get(invoice.status) != body.status:
        raise HTTPException(
            status_code=409, detail=f"cannot mark a '{invoice.status}' invoice as '{body.status}'"
        )
    invoice.status = body.status
    now = datetime.now(UTC)
    if body.status == "issued":
        invoice.issued_at = now
    else:
        invoice.paid_at = now
    await db.flush()
    await db.refresh(invoice)
    await record_audit_event(
        db,
        tenant_id=invoice.tenant_id,
        actor_type="platform_admin",
        actor_id=admin.sub,
        action=f"invoice.{body.status}",
        target_type="invoice",
        target_id=str(invoice.id),
        metadata={"month": invoice.month},
    )
    return invoice


@router.post("/invoices/generate")
async def generate_invoices(month: str | None = None) -> dict[str, int | str]:
    """On-demand equivalent of the nightly-on-the-1st APScheduler job
    (main.py) — same relationship as POST /internal/rollup has to its own
    scheduled job."""
    month = month or datetime.now(UTC).strftime("%Y-%m")
    created = await billing.generate_invoices_for_month(month)
    return {"month": month, "invoices_created": created}

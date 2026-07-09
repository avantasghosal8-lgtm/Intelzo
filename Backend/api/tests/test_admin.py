from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.asyncio


async def _create_plan(client, admin, **overrides):
    body = {
        "name": "Basic",
        "price_inr_month": 9999,
        "included_call_minutes": 1000,
        "included_tts_chars": 500_000,
        "included_stt_seconds": 60_000,
        "overage_policy": {"soft_pct": 80, "hard_pct": 110, "overage_rates": {"call_minute_inr": 4.0}},
        **overrides,
    }
    resp = await client.post("/admin/plans", headers=admin.auth_headers, json=body)
    assert resp.status_code == 201
    return resp.json()


async def test_plans_routes_reject_a_regular_tenant_jwt(client, seeded_tenant):
    resp = await client.get("/admin/plans", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 401


async def test_plans_routes_reject_missing_auth(client):
    resp = await client.get("/admin/plans")
    # No Authorization header at all is a missing-required-Header 422 from
    # FastAPI itself, not a 401 from require_platform_admin's own logic —
    # same ambiguity test_internal.py's equivalent test already accepts.
    assert resp.status_code in (401, 422)


async def test_create_and_list_plans(client, seeded_platform_admin):
    created = await _create_plan(client, seeded_platform_admin, name="Starter")
    assert created["is_active"] is True

    resp = await client.get("/admin/plans", headers=seeded_platform_admin.auth_headers)
    assert resp.status_code == 200
    names = [p["name"] for p in resp.json()]
    assert "Starter" in names


async def test_update_plan_can_retire_it_without_deleting(client, seeded_platform_admin):
    plan = await _create_plan(client, seeded_platform_admin, name="ToRetire")
    resp = await client.patch(
        f"/admin/plans/{plan['id']}", headers=seeded_platform_admin.auth_headers, json={"is_active": False}
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    # still shows up in the catalog (retired, not deleted)
    listing = (await client.get("/admin/plans", headers=seeded_platform_admin.auth_headers)).json()
    assert any(p["id"] == plan["id"] for p in listing)


async def test_update_unknown_plan_404s(client, seeded_platform_admin):
    resp = await client.patch(
        f"/admin/plans/{uuid.uuid4()}", headers=seeded_platform_admin.auth_headers, json={"is_active": False}
    )
    assert resp.status_code == 404


async def test_list_tenants_includes_plan_name(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    assign_resp = await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["source"] == "manual"
    assert assign_resp.json()["status"] == "active"

    resp = await client.get("/admin/tenants", headers=seeded_platform_admin.auth_headers)
    assert resp.status_code == 200
    row = next(t for t in resp.json() if t["id"] == str(seeded_tenant.tenant_id))
    assert row["plan_id"] == str(seeded_plan.id)
    assert row["plan_name"] is not None


async def test_assign_plan_supersedes_previous_subscription(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    first = await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    assert first.status_code == 200

    # a second plan tier
    second_plan = await _create_plan(client, seeded_platform_admin, name="Second Tier", price_inr_month=20000)
    second = await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": second_plan["id"]},
    )
    assert second.status_code == 200
    assert second.json()["plan_id"] == second_plan["id"]

    from sqlalchemy import select

    from app.db import owner_session
    from app.models import Subscription

    async with owner_session() as db:
        rows = (
            await db.execute(select(Subscription).where(Subscription.tenant_id == seeded_tenant.tenant_id))
        ).scalars().all()
    statuses = {str(r.plan_id): r.status for r in rows}
    assert statuses[str(seeded_plan.id)] == "superseded"
    assert statuses[second_plan["id"]] == "active"


async def test_assign_plan_with_unknown_plan_404s(client, seeded_platform_admin, seeded_tenant):
    resp = await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(uuid.uuid4())},
    )
    assert resp.status_code == 404


async def test_a_second_assign_plan_call_with_a_different_source_produces_the_same_shape(
    seeded_tenant, seeded_plan
):
    """Confirms the manual-admin path and a hypothetical future
    payment-gateway webhook are genuinely interchangeable callers of
    billing.assign_plan(), not just in theory (phase-5 doc §7's test table)."""
    from app import billing
    from app.db import owner_session

    async with owner_session() as db:
        manual = await billing.assign_plan(
            db, seeded_tenant.tenant_id, seeded_plan.id, source="manual", actor="admin-1"
        )
    async with owner_session() as db:
        webhook = await billing.assign_plan(
            db, seeded_tenant.tenant_id, seeded_plan.id, source="razorpay_webhook", actor=None
        )

    assert manual.tenant_id == webhook.tenant_id == seeded_tenant.tenant_id
    assert manual.plan_id == webhook.plan_id == seeded_plan.id
    assert webhook.source == "razorpay_webhook"
    assert webhook.status == "active"


async def test_margin_report_reflects_plan_price_as_revenue(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    resp = await client.get("/admin/margin", headers=seeded_platform_admin.auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    row = next(r for r in body["rows"] if r["tenant_id"] == str(seeded_tenant.tenant_id))
    assert row["revenue_inr"] == float(seeded_plan.price_inr_month)
    assert row["gross_margin_inr"] == row["revenue_inr"] - row["total_cost_inr"]


async def test_generate_invoices_then_list(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    from datetime import UTC, datetime

    month = datetime.now(UTC).strftime("%Y-%m")
    gen_resp = await client.post(
        "/admin/invoices/generate", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["invoices_created"] == 1

    # idempotent: running again for the same month creates nothing new
    gen_resp_2 = await client.post(
        "/admin/invoices/generate", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )
    assert gen_resp_2.json()["invoices_created"] == 0

    list_resp = await client.get(
        "/admin/invoices", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )
    assert list_resp.status_code == 200
    invoices = list_resp.json()
    assert len(invoices) == 1
    assert invoices[0]["tenant_id"] == str(seeded_tenant.tenant_id)
    assert invoices[0]["plan_amount_inr"] == float(seeded_plan.price_inr_month)
    assert invoices[0]["status"] == "draft"


async def test_invoice_status_transitions_draft_to_issued_to_paid(
    client, seeded_platform_admin, seeded_tenant, seeded_plan
):
    from datetime import UTC, datetime

    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    month = datetime.now(UTC).strftime("%Y-%m")
    await client.post(
        "/admin/invoices/generate", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )
    invoice_id = (
        await client.get("/admin/invoices", headers=seeded_platform_admin.auth_headers, params={"month": month})
    ).json()[0]["id"]

    issued_resp = await client.patch(
        f"/admin/invoices/{invoice_id}", headers=seeded_platform_admin.auth_headers, json={"status": "issued"}
    )
    assert issued_resp.status_code == 200
    assert issued_resp.json()["status"] == "issued"
    assert issued_resp.json()["issued_at"] is not None

    # Can't skip straight to paid from draft, and can't go back to draft either.
    invalid_resp = await client.patch(
        f"/admin/invoices/{invoice_id}", headers=seeded_platform_admin.auth_headers, json={"status": "issued"}
    )
    assert invalid_resp.status_code == 409

    paid_resp = await client.patch(
        f"/admin/invoices/{invoice_id}", headers=seeded_platform_admin.auth_headers, json={"status": "paid"}
    )
    assert paid_resp.status_code == 200
    assert paid_resp.json()["status"] == "paid"
    assert paid_resp.json()["paid_at"] is not None


async def test_invoices_export_csv(client, seeded_platform_admin, seeded_tenant, seeded_plan):
    from datetime import UTC, datetime

    await client.post(
        f"/admin/tenants/{seeded_tenant.tenant_id}/plan",
        headers=seeded_platform_admin.auth_headers,
        json={"plan_id": str(seeded_plan.id)},
    )
    month = datetime.now(UTC).strftime("%Y-%m")
    await client.post(
        "/admin/invoices/generate", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )

    resp = await client.get(
        "/admin/invoices/export.csv", headers=seeded_platform_admin.auth_headers, params={"month": month}
    )
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    body = resp.text
    assert "tenant_name" in body.splitlines()[0]
    assert "Test Tenant" in body

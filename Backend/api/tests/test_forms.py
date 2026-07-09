"""Tests for app/routers/forms.py (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §5)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


def _booking_form_fields():
    return [
        {"name": "customer_name", "type": "string", "label": "Name", "required": True},
        {"name": "email", "type": "email", "label": "Email", "confirm": True},
        {"name": "checkin_date", "type": "date", "label": "Check-in date", "allow_past": False},
        {"name": "phone", "type": "phone", "label": "Phone"},
        {"name": "party_size", "type": "number", "label": "Party size", "min": 1, "max": 12},
    ]


async def _create_form(client, tenant, *, name="Booking intake", fields=None):
    resp = await client.post(
        "/forms",
        headers=tenant.auth_headers,
        json={"name": name, "description": "Collected at booking time", "fields": fields or _booking_form_fields()},
    )
    assert resp.status_code == 201
    return resp.json()


async def test_create_and_list_forms(client, seeded_tenant):
    created = await _create_form(client, seeded_tenant)
    assert created["name"] == "Booking intake"
    assert len(created["fields"]) == 5
    assert created["fields"][1]["type"] == "email"
    assert created["fields"][1]["confirm"] is True

    resp = await client.get("/forms", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    names = [f["name"] for f in resp.json()]
    assert "Booking intake" in names


async def test_get_single_form(client, seeded_tenant):
    created = await _create_form(client, seeded_tenant)
    resp = await client.get(f"/forms/{created['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


async def test_update_form_replaces_fields(client, seeded_tenant):
    created = await _create_form(client, seeded_tenant)
    resp = await client.patch(
        f"/forms/{created['id']}",
        headers=seeded_tenant.auth_headers,
        json={"name": "Renamed", "description": "", "fields": [{"name": "note", "type": "string"}]},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed"
    assert len(resp.json()["fields"]) == 1
    assert resp.json()["fields"][0]["name"] == "note"


async def test_delete_form(client, seeded_tenant):
    created = await _create_form(client, seeded_tenant)
    resp = await client.delete(f"/forms/{created['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204
    listed = await client.get("/forms", headers=seeded_tenant.auth_headers)
    assert created["id"] not in [f["id"] for f in listed.json()]


async def test_cannot_see_another_tenants_form(client, seeded_tenant, seeded_tenant_2):
    other = await _create_form(client, seeded_tenant_2)
    resp = await client.get(f"/forms/{other['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_viewer_cannot_create_form(client, seeded_tenant_viewer):
    resp = await client.post(
        "/forms", headers=seeded_tenant_viewer.auth_headers, json={"name": "x", "fields": []}
    )
    assert resp.status_code == 403


async def test_create_form_rejects_invalid_field_type(client, seeded_tenant):
    resp = await client.post(
        "/forms",
        headers=seeded_tenant.auth_headers,
        json={"name": "x", "fields": [{"name": "f", "type": "not_a_real_type"}]},
    )
    assert resp.status_code == 422


async def test_create_form_rejects_unknown_field_key(client, seeded_tenant):
    """`FlowVariable` is `extra="forbid"` — a typo'd field key must 422,
    not silently drop the key."""
    resp = await client.post(
        "/forms",
        headers=seeded_tenant.auth_headers,
        json={"name": "x", "fields": [{"name": "f", "type": "string", "requird": True}]},
    )
    assert resp.status_code == 422


async def test_delete_form_referenced_by_flow_extraction_returns_409(client, seeded_tenant):
    form = await _create_form(client, seeded_tenant)

    create_resp = await client.post(
        "/call-flows",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Prompt flow with extraction",
            "flow_json": {"type": "prompt", "system_prompt": "You are a receptionist.", "greeting": "Hi!"},
            "extraction_form_id": form["id"],
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["extraction_form_id"] == form["id"]

    resp = await client.delete(f"/forms/{form['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 409


async def test_form_captures_export_csv_empty(client, seeded_tenant):
    form = await _create_form(client, seeded_tenant)
    resp = await client.get(f"/forms/{form['id']}/captures/export.csv", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    text = resp.content.decode("utf-8-sig")
    assert "call_id" in text.splitlines()[0]


async def test_form_captures_count_empty(client, seeded_tenant):
    form = await _create_form(client, seeded_tenant)
    resp = await client.get(f"/forms/{form['id']}/captures/count", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"count": 0}

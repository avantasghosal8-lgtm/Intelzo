from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.call_analysis import analyze_call
from app.db import owner_session
from app.models import Call, CallFlow, TelephonyEndpoint

pytestmark = pytest.mark.asyncio


async def _make_call(seeded_tenant, *, duration_seconds=60, with_transcript=True):
    from app.models import Transcript

    call_id = uuid.uuid4()
    started = datetime.now(UTC) - timedelta(minutes=5)
    async with owner_session() as db:
        db.add(
            Call(
                id=call_id,
                tenant_id=seeded_tenant.tenant_id,
                endpoint_id=seeded_tenant.endpoint_id,
                direction="inbound",
                started_at=started,
                answered_at=started,
                ended_at=started + timedelta(seconds=duration_seconds),
                duration_seconds=duration_seconds,
                status="completed",
            )
        )
        if with_transcript:
            await db.flush()
            db.add(
                Transcript(
                    tenant_id=seeded_tenant.tenant_id, call_id=call_id, seq=0, speaker="agent", text="Hello!"
                )
            )
            db.add(
                Transcript(
                    tenant_id=seeded_tenant.tenant_id,
                    call_id=call_id,
                    seq=1,
                    speaker="user",
                    text="I'd like to book an appointment.",
                )
            )
    return call_id


async def test_analyze_call_skips_when_sarvam_not_configured(seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "")
    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)
    assert result is None


async def test_analyze_call_skips_short_calls(seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    call_id = await _make_call(seeded_tenant, duration_seconds=5)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)
    assert result is None


async def test_analyze_call_skips_calls_with_no_transcript(seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    call_id = await _make_call(seeded_tenant, with_transcript=False)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)
    assert result is None


# -- Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6) --


async def test_analyze_call_extracts_form_data_for_prompt_type_flow(seeded_tenant, monkeypatch):
    from sqlalchemy import select

    from app.models import CallCapture, Form
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    form_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            Form(
                id=form_id,
                tenant_id=seeded_tenant.tenant_id,
                name="Booking intake",
                fields=[
                    {"name": "customer_name", "type": "string"},
                    {"name": "preferred_date", "type": "date"},
                ],
            )
        )
        await db.flush()
        flow = await db.get(CallFlow, seeded_tenant.call_flow_id)
        flow.extraction_form_id = form_id

    async def fake_complete(self, *, system, messages):
        if "Extract the following details" in system:
            return json.dumps({"customer_name": "Arjun", "preferred_date": "2026-08-20"})
        return json.dumps({"summary": "Booking request", "sentiment": "positive", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)

    assert result is not None  # summary/sentiment analysis still runs independently

    async with owner_session() as db:
        capture = (
            await db.execute(select(CallCapture).where(CallCapture.call_id == call_id))
        ).scalar_one_or_none()
    assert capture is not None
    assert capture.source == "post_call"
    assert capture.form_id == form_id
    assert capture.data == {"customer_name": "Arjun", "preferred_date": "2026-08-20"}


async def test_analyze_call_extraction_skips_when_no_extraction_form_set(seeded_tenant, monkeypatch):
    from sqlalchemy import select

    from app.models import CallCapture
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return json.dumps({"summary": "x", "sentiment": "neutral", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        await analyze_call(db, call)

    async with owner_session() as db:
        capture = (
            await db.execute(select(CallCapture).where(CallCapture.call_id == call_id))
        ).scalar_one_or_none()
    assert capture is None


async def test_analyze_call_extraction_only_includes_validated_fields(seeded_tenant, monkeypatch):
    """The LLM returns a value for `email` that fails the type's own
    validation (Phase 8's `validate_typed_value`) — it's dropped, not
    stored as garbage; the field that did validate is kept."""
    from sqlalchemy import select

    from app.models import CallCapture, Form
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    form_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            Form(
                id=form_id,
                tenant_id=seeded_tenant.tenant_id,
                name="Contact intake",
                fields=[
                    {"name": "customer_name", "type": "string"},
                    {"name": "email", "type": "email"},
                ],
            )
        )
        await db.flush()
        flow = await db.get(CallFlow, seeded_tenant.call_flow_id)
        flow.extraction_form_id = form_id

    async def fake_complete(self, *, system, messages):
        if "Extract the following details" in system:
            return json.dumps({"customer_name": "Arjun", "email": "not-an-email"})
        return json.dumps({"summary": "x", "sentiment": "neutral", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        await analyze_call(db, call)

    async with owner_session() as db:
        capture = (
            await db.execute(select(CallCapture).where(CallCapture.call_id == call_id))
        ).scalar_one_or_none()
    assert capture is not None
    assert capture.data == {"customer_name": "Arjun"}


async def test_analyze_call_extraction_llm_failure_does_not_crash_analysis(seeded_tenant, monkeypatch):
    """A transient Sarvam failure on the extraction task must not prevent
    the independent summary/sentiment analysis from completing (and must
    not turn into an unhandled 500 on the call-completion request)."""
    from sqlalchemy import select

    from app.models import CallCapture, Form
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    form_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            Form(id=form_id, tenant_id=seeded_tenant.tenant_id, name="x", fields=[{"name": "f", "type": "string"}])
        )
        await db.flush()
        flow = await db.get(CallFlow, seeded_tenant.call_flow_id)
        flow.extraction_form_id = form_id

    async def fake_complete(self, *, system, messages):
        if "Extract the following details" in system:
            raise RuntimeError("Sarvam is down")
        return json.dumps({"summary": "x", "sentiment": "neutral", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)

    assert result is not None
    assert result.summary == "x"

    async with owner_session() as db:
        capture = (
            await db.execute(select(CallCapture).where(CallCapture.call_id == call_id))
        ).scalar_one_or_none()
    assert capture is None


async def test_analyze_call_success(seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return json.dumps(
            {"summary": "Caller wants to book an appointment.", "sentiment": "positive", "tags": ["booking"]}
        )

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)

    assert result is not None
    assert result.sentiment == "positive"
    assert "appointment" in result.summary
    assert result.tags == ["booking"]
    assert result.goal_achieved is None  # prompt-type flow has no success_criteria


async def test_analyze_call_judges_goal_against_workflow_success_criteria(seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    # Swap the seeded endpoint's flow for a workflow-type one with success_criteria.
    workflow_flow_id = uuid.uuid4()
    async with owner_session() as db:
        db.add(
            CallFlow(
                id=workflow_flow_id,
                tenant_id=seeded_tenant.tenant_id,
                name="booking",
                flow_group_id=workflow_flow_id,
                version=1,
                status="published",
                flow_json={
                    "type": "workflow",
                    "settings": {"persona_prompt": "x", "success_criteria": "An appointment was booked."},
                    "variables": [],
                    "nodes": [
                        {"id": "start", "kind": "start", "greeting": "hi"},
                        {"id": "end", "kind": "end", "closing": "bye"},
                    ],
                    "edges": [{"from": "start", "to": "end"}],
                },
            )
        )
        await db.flush()
        endpoint = await db.get(TelephonyEndpoint, seeded_tenant.endpoint_id)
        endpoint.call_flow_id = workflow_flow_id

    captured_system = {}

    async def fake_complete(self, *, system, messages):
        captured_system["value"] = system
        return json.dumps(
            {"summary": "Booked.", "sentiment": "positive", "goal_achieved": True, "goal_reason": "Confirmed a slot.", "tags": []}
        )

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)

    assert result.goal_achieved is True
    assert result.goal_reason == "Confirmed a slot."
    assert "An appointment was booked." in captured_system["value"]


async def test_analyze_call_repairs_once_then_gives_up(seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    responses = iter(["not json at all", "still not json"])

    async def fake_complete(self, *, system, messages):
        return next(responses)

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)
    assert result is None


async def test_analyze_call_repairs_on_second_attempt(seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    responses = iter(["not json", json.dumps({"summary": "ok", "sentiment": "neutral", "tags": []})])

    async def fake_complete(self, *, system, messages):
        return next(responses)

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        result = await analyze_call(db, call)
    assert result is not None
    assert result.summary == "ok"


async def test_reanalyze_upserts_rather_than_duplicating(seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    call_id = await _make_call(seeded_tenant)

    async def fake_complete_v1(self, *, system, messages):
        return json.dumps({"summary": "first pass", "sentiment": "neutral", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete_v1)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        first = await analyze_call(db, call)
    first_id = first.id

    async def fake_complete_v2(self, *, system, messages):
        return json.dumps({"summary": "second pass", "sentiment": "negative", "tags": ["angry"]})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete_v2)
    async with owner_session() as db:
        call = await db.get(Call, call_id)
        second = await analyze_call(db, call)

    assert second.id == first_id  # same row, updated in place
    assert second.summary == "second pass"
    assert second.sentiment == "negative"


# -- API endpoints -----------------------------------------------------------


async def test_get_analysis_404_before_any_analysis_exists(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant)
    resp = await client.get(f"/calls/{call_id}/analysis", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_reanalyze_501_when_sarvam_not_configured(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant)
    resp = await client.post(f"/calls/{call_id}/reanalyze", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 501


async def test_reanalyze_then_get_analysis(client, seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return json.dumps({"summary": "All good.", "sentiment": "positive", "tags": ["booking"]})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    reanalyze_resp = await client.post(f"/calls/{call_id}/reanalyze", headers=seeded_tenant.auth_headers)
    assert reanalyze_resp.status_code == 200
    assert reanalyze_resp.json()["sentiment"] == "positive"

    get_resp = await client.get(f"/calls/{call_id}/analysis", headers=seeded_tenant.auth_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["summary"] == "All good."


async def test_reanalyze_422_when_llm_never_returns_valid_json(client, seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return "not json"

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_id = await _make_call(seeded_tenant)
    resp = await client.post(f"/calls/{call_id}/reanalyze", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 422


async def test_viewer_cannot_reanalyze(client, seeded_tenant_viewer):
    call_id = await _make_call(seeded_tenant_viewer)
    resp = await client.post(f"/calls/{call_id}/reanalyze", headers=seeded_tenant_viewer.auth_headers)
    assert resp.status_code == 403


async def test_cannot_get_another_tenants_analysis(client, seeded_tenant, seeded_tenant_2):
    call_id = await _make_call(seeded_tenant_2)
    resp = await client.get(f"/calls/{call_id}/analysis", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


# -- transcript search ---------------------------------------------------------


async def test_transcript_search_finds_matching_call(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant)  # transcript mentions "book an appointment"
    other_call_id = await _make_call(seeded_tenant, with_transcript=False)

    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"transcript_q": "appointment booking"}
    )
    assert resp.status_code == 200
    ids = [c["id"] for c in resp.json()["items"]]
    assert str(call_id) in ids
    assert str(other_call_id) not in ids


async def test_transcript_search_scoped_to_tenant(client, seeded_tenant, seeded_tenant_2):
    await _make_call(seeded_tenant_2)  # has "book an appointment" transcript too
    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"transcript_q": "appointment"}
    )
    assert resp.status_code == 200
    assert resp.json()["items"] == []


# -- sentiment-triggered automations -------------------------------------------


async def test_automation_fires_on_matching_sentiment(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import RunResult, WebhookAdapter
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return json.dumps({"summary": "Caller was upset.", "sentiment": "negative", "tags": ["complaint"]})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    sent_payloads = []

    async def fake_send(self, config, credentials, payload, *, operation=None):
        sent_payloads.append(payload)
        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector_resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Alert", "config": {"url": "https://example.test/hook"}},
    )
    connector_id = connector_resp.json()["id"]
    await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Alert on negative sentiment",
            "trigger_filter": {"status": "any", "sentiment": "negative"},
            "connector_id": connector_id,
            "action_template": {"summary": "{{call_summary}}"},
        },
    )

    from app.settings import settings as backend_settings

    service_headers = {"X-Service-Token": backend_settings.service_token}
    start_resp = await client.post(
        "/internal/calls",
        headers=service_headers,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
        },
    )
    call_id = start_resp.json()["call_id"]
    await client.post(
        f"/internal/calls/{call_id}/transcript-batch",
        headers=service_headers,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "items": [{"seq": 0, "speaker": "user", "text": "This is terrible service!"}],
        },
    )
    # answered/ended 30s apart, not the same instant — duration_seconds=0
    # would make analyze_call correctly skip this call as too short (< 10s),
    # which is the real, separately-tested behavior, not what this test is
    # trying to exercise (a sentiment-triggered automation actually firing).
    answered = (datetime.now(UTC) - timedelta(seconds=30)).isoformat()
    ended = datetime.now(UTC).isoformat()
    await client.patch(
        f"/internal/calls/{call_id}",
        headers=service_headers,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "answered_at": answered,
            "ended_at": ended,
            "status": "completed",
        },
    )

    assert len(sent_payloads) == 1
    assert sent_payloads[0]["summary"] == "Caller was upset."


async def test_automation_with_sentiment_filter_does_not_fire_on_positive_call(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import RunResult, WebhookAdapter
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return json.dumps({"summary": "All good.", "sentiment": "positive", "tags": []})

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    call_count = 0

    async def fake_send(self, config, credentials, payload, *, operation=None):
        nonlocal call_count
        call_count += 1
        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector_resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Alert", "config": {"url": "https://example.test/hook"}},
    )
    connector_id = connector_resp.json()["id"]
    await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Alert on negative sentiment",
            "trigger_filter": {"status": "any", "sentiment": "negative"},
            "connector_id": connector_id,
            "action_template": {},
        },
    )

    service_headers = {"X-Service-Token": settings.service_token}
    start_resp = await client.post(
        "/internal/calls",
        headers=service_headers,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
        },
    )
    call_id = start_resp.json()["call_id"]
    await client.post(
        f"/internal/calls/{call_id}/transcript-batch",
        headers=service_headers,
        json={"tenant_id": str(seeded_tenant.tenant_id), "items": [{"seq": 0, "speaker": "user", "text": "Great!"}]},
    )
    # answered/ended 30s apart, not the same instant — duration_seconds=0
    # would make analyze_call correctly skip this call as too short (< 10s),
    # which is the real, separately-tested behavior, not what this test is
    # trying to exercise (a sentiment-triggered automation actually firing).
    answered = (datetime.now(UTC) - timedelta(seconds=30)).isoformat()
    ended = datetime.now(UTC).isoformat()
    await client.patch(
        f"/internal/calls/{call_id}",
        headers=service_headers,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "answered_at": answered,
            "ended_at": ended,
            "status": "completed",
        },
    )

    assert call_count == 0

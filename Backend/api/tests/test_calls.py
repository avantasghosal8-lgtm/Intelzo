from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.asyncio


async def _make_call(
    seeded_tenant,
    *,
    status="completed",
    offset_hours=0,
    recording_s3_key=None,
    caller_id=None,
    duration_seconds=30,
):
    from app.db import owner_session
    from app.models import Call

    call_id = uuid.uuid4()
    started = datetime.now(UTC) - timedelta(hours=offset_hours)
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
                status=status,
                recording_s3_key=recording_s3_key,
                caller_id=caller_id,
            )
        )
    return call_id


async def test_list_calls_filters_by_status(client, seeded_tenant):
    completed_id = await _make_call(seeded_tenant, status="completed")
    await _make_call(seeded_tenant, status="failed")

    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"status": "completed"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == str(completed_id)


async def test_cannot_see_another_tenants_call(client, seeded_tenant, seeded_tenant_2):
    other_call_id = await _make_call(seeded_tenant_2)
    resp = await client.get(f"/calls/{other_call_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_get_call_detail_has_recording_flag(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant, recording_s3_key="recordings/x.wav")
    resp = await client.get(f"/calls/{call_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.json()["has_recording"] is True


async def test_transcript_ordering(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant)
    from app.db import owner_session
    from app.models import Transcript

    async with owner_session() as db:
        db.add(
            Transcript(
                tenant_id=seeded_tenant.tenant_id, call_id=call_id, seq=2, speaker="user", text="second"
            )
        )
        db.add(
            Transcript(
                tenant_id=seeded_tenant.tenant_id, call_id=call_id, seq=1, speaker="agent", text="first"
            )
        )

    resp = await client.get(f"/calls/{call_id}/transcript", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    items = resp.json()
    assert [i["text"] for i in items] == ["first", "second"]


async def test_recording_url_501_when_unconfigured(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant, recording_s3_key="recordings/x.wav")
    resp = await client.get(f"/calls/{call_id}/recording-url", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 501


async def test_recording_url_404_when_configured_but_no_recording(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "object_storage_bucket", "test-bucket")
    monkeypatch.setattr(settings, "object_storage_access_key", "test-key")
    monkeypatch.setattr(settings, "object_storage_secret_key", "test-secret")

    call_id = await _make_call(seeded_tenant, recording_s3_key=None)
    resp = await client.get(f"/calls/{call_id}/recording-url", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_recording_url_returns_url_when_configured_and_present(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "object_storage_bucket", "test-bucket")
    monkeypatch.setattr(settings, "object_storage_access_key", "test-key")
    monkeypatch.setattr(settings, "object_storage_secret_key", "test-secret")

    call_id = await _make_call(seeded_tenant, recording_s3_key="recordings/x.wav")
    resp = await client.get(f"/calls/{call_id}/recording-url", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert "test-bucket" in resp.json()["url"]


async def test_list_calls_search_by_caller(client, seeded_tenant):
    match_id = await _make_call(seeded_tenant, caller_id="+919876543210")
    await _make_call(seeded_tenant, caller_id="+911112223334")

    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"q": "98765"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert [i["id"] for i in items] == [str(match_id)]


async def test_list_calls_sort_by_duration(client, seeded_tenant):
    short_id = await _make_call(seeded_tenant, duration_seconds=10)
    long_id = await _make_call(seeded_tenant, duration_seconds=300)

    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"sort": "duration_seconds"}
    )
    assert resp.status_code == 200
    ids = [i["id"] for i in resp.json()["items"]]
    assert ids.index(str(short_id)) < ids.index(str(long_id))

    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"sort": "-duration_seconds"}
    )
    ids = [i["id"] for i in resp.json()["items"]]
    assert ids.index(str(long_id)) < ids.index(str(short_id))


async def test_list_calls_invalid_sort_rejected(client, seeded_tenant):
    resp = await client.get(
        "/calls", headers=seeded_tenant.auth_headers, params={"sort": "caller_id; DROP"}
    )
    assert resp.status_code == 422


async def test_export_csv(client, seeded_tenant, seeded_tenant_2):
    own_id = await _make_call(seeded_tenant, caller_id="+919876543210")
    await _make_call(seeded_tenant_2, caller_id="+910000000000")

    resp = await client.get("/calls/export.csv", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    # UTF-8 BOM so Excel opens it with the right encoding.
    assert resp.content.startswith(b"\xef\xbb\xbf")

    body = resp.content.decode("utf-8-sig")
    lines = [line for line in body.split("\r\n") if line]
    assert lines[0].startswith("id,started_at")
    assert any(str(own_id) in line for line in lines[1:])
    # Cross-tenant isolation: the other tenant's call never shows up.
    assert not any("+910000000000" in line for line in lines)


async def test_export_csv_respects_filters(client, seeded_tenant):
    await _make_call(seeded_tenant, status="completed")
    await _make_call(seeded_tenant, status="failed")

    resp = await client.get(
        "/calls/export.csv",
        headers=seeded_tenant.auth_headers,
        params={"status": "failed"},
    )
    body = resp.content.decode("utf-8-sig")
    data_lines = [line for line in body.split("\r\n")[1:] if line]
    assert len(data_lines) == 1
    assert ",failed," in data_lines[0]


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


async def test_get_call_capture_404_when_none_exists(client, seeded_tenant):
    call_id = await _make_call(seeded_tenant)
    resp = await client.get(f"/calls/{call_id}/capture", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404


async def test_cannot_see_another_tenants_call_capture(client, seeded_tenant, seeded_tenant_2):
    import uuid as uuid_module

    from app.db import owner_session
    from app.models import CallCapture

    other_call_id = await _make_call(seeded_tenant_2)
    async with owner_session() as db:
        db.add(
            CallCapture(
                id=uuid_module.uuid4(),
                tenant_id=seeded_tenant_2.tenant_id,
                call_id=other_call_id,
                call_flow_id=seeded_tenant_2.call_flow_id,
                data={"customer_name": "Someone Else"},
            )
        )

    resp = await client.get(f"/calls/{other_call_id}/capture", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 404

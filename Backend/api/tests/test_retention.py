from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app import retention
from app.db import owner_session
from app.models import Call
from app.settings import settings

pytestmark = pytest.mark.asyncio


class _FakeS3Client:
    def __init__(self):
        self.deleted: list[tuple[str, str]] = []

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        self.deleted.append((Bucket, Key))


async def _make_call(seeded_tenant, *, days_old: int, recording_s3_key: str | None) -> uuid.UUID:
    call_id = uuid.uuid4()
    started = datetime.now(UTC) - timedelta(days=days_old)
    async with owner_session() as db:
        db.add(
            Call(
                id=call_id,
                tenant_id=seeded_tenant.tenant_id,
                endpoint_id=seeded_tenant.endpoint_id,
                direction="inbound",
                started_at=started,
                status="completed",
                recording_s3_key=recording_s3_key,
            )
        )
    return call_id


@pytest.fixture(autouse=True)
def _configure_object_storage(monkeypatch):
    monkeypatch.setattr(settings, "object_storage_bucket", "test-bucket")


async def test_purges_recordings_older_than_tenant_retention(seeded_tenant, monkeypatch):
    fake_client = _FakeS3Client()
    monkeypatch.setattr(retention, "get_s3_client", lambda: fake_client)

    old_call = await _make_call(seeded_tenant, days_old=100, recording_s3_key="recordings/old.wav")
    recent_call = await _make_call(seeded_tenant, days_old=1, recording_s3_key="recordings/recent.wav")

    deleted_count = await retention.purge_expired_recordings()

    assert deleted_count == 1
    assert fake_client.deleted == [("test-bucket", "recordings/old.wav")]

    async with owner_session() as db:
        old = await db.get(Call, old_call)
        recent = await db.get(Call, recent_call)
    assert old.recording_s3_key is None
    assert recent.recording_s3_key == "recordings/recent.wav"


async def test_respects_per_tenant_retention_override(seeded_tenant, monkeypatch):
    from app.models import Tenant

    async with owner_session() as db:
        tenant = await db.get(Tenant, seeded_tenant.tenant_id)
        tenant.recording_retention_days = 7

    fake_client = _FakeS3Client()
    monkeypatch.setattr(retention, "get_s3_client", lambda: fake_client)

    call_id = await _make_call(seeded_tenant, days_old=10, recording_s3_key="recordings/x.wav")

    deleted_count = await retention.purge_expired_recordings()

    assert deleted_count == 1
    async with owner_session() as db:
        call = await db.get(Call, call_id)
    assert call.recording_s3_key is None


async def test_no_op_when_object_storage_unconfigured(seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "object_storage_bucket", "")
    await _make_call(seeded_tenant, days_old=200, recording_s3_key="recordings/old.wav")

    deleted_count = await retention.purge_expired_recordings()
    assert deleted_count == 0


async def test_purge_recordings_endpoint_requires_service_token(client):
    resp = await client.post("/internal/purge-recordings")
    assert resp.status_code in (401, 422)

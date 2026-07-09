from __future__ import annotations

from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet

from app.settings import settings

pytestmark = pytest.mark.asyncio

SERVICE_HEADERS = {"X-Service-Token": settings.service_token}


@pytest.fixture(autouse=True)
def _fake_encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", Fernet.generate_key().decode())


async def _create_webhook_connector(client, tenant, *, url="https://example.test/hook", secret=None, name="Hook"):
    body = {"type": "webhook", "name": name, "config": {"url": url}}
    if secret:
        body["credentials"] = {"secret": secret}
    resp = await client.post("/connectors", headers=tenant.auth_headers, json=body)
    assert resp.status_code == 201
    return resp.json()


async def test_create_connector_without_credentials(client, seeded_tenant):
    body = await _create_webhook_connector(client, seeded_tenant)
    assert body["type"] == "webhook"
    assert body["credentials_preview"] == ""
    assert "credentials" not in body
    assert "credentials_encrypted" not in body


async def test_create_connector_with_credentials_masks_preview(client, seeded_tenant):
    body = await _create_webhook_connector(client, seeded_tenant, secret="super-secret-value")
    assert body["credentials_preview"] == "…alue"


async def test_create_connector_with_credentials_501_when_encryption_unconfigured(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", "")
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "x", "config": {"url": "https://x.test"}, "credentials": {"secret": "s"}},
    )
    assert resp.status_code == 501


async def test_create_connector_without_credentials_works_even_when_encryption_unconfigured(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", "")
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "x", "config": {"url": "https://x.test"}},
    )
    assert resp.status_code == 201


async def test_create_connector_rejects_unknown_type(client, seeded_tenant):
    resp = await client.post(
        "/connectors", headers=seeded_tenant.auth_headers, json={"type": "carrier_pigeon", "name": "x", "config": {}}
    )
    assert resp.status_code == 422


async def test_update_connector(client, seeded_tenant):
    body = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.patch(
        f"/connectors/{body['id']}",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "Renamed", "config": {"url": "https://new.test"}},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed"
    assert resp.json()["config"]["url"] == "https://new.test"


async def test_delete_connector(client, seeded_tenant):
    body = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.delete(f"/connectors/{body['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204
    listed = await client.get("/connectors", headers=seeded_tenant.auth_headers)
    assert body["id"] not in [c["id"] for c in listed.json()]


async def test_delete_connector_with_run_history_returns_409_not_500(client, seeded_tenant, monkeypatch):
    """Found live while browser-verifying Phase 8's test console: a
    connector that's ever been test-sent has a real ActionRun row
    (action_runs.connector_id has no cascade — it's an audit trail), so
    deleting it must 409 cleanly, not 500."""
    from app.connector_adapters import RunResult, WebhookAdapter

    async def fake_send(self, config, credentials, payload, *, operation=None):
        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    body = await _create_webhook_connector(client, seeded_tenant)
    test_resp = await client.post(f"/connectors/{body['id']}/test", headers=seeded_tenant.auth_headers)
    assert test_resp.status_code == 200

    resp = await client.delete(f"/connectors/{body['id']}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 409
    assert "run history" in resp.json()["detail"]


async def test_cannot_see_another_tenants_connector(client, seeded_tenant, seeded_tenant_2):
    other = await _create_webhook_connector(client, seeded_tenant_2)
    resp = await client.patch(
        f"/connectors/{other['id']}",
        headers=seeded_tenant.auth_headers,
        json={"type": "webhook", "name": "x", "config": {}},
    )
    assert resp.status_code == 404


async def test_viewer_cannot_create_connector(client, seeded_tenant_viewer):
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant_viewer.auth_headers,
        json={"type": "webhook", "name": "x", "config": {"url": "https://x.test"}},
    )
    assert resp.status_code == 403


async def test_webhook_test_send_success(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter

    async def fake_send(self, config, credentials, payload, *, operation=None):
        from app.connector_adapters import RunResult

        return RunResult(ok=True, response_summary={"status_code": 200, "body": "ok"})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    body = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.post(f"/connectors/{body['id']}/test", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "sent"
    assert run["trigger"] == "test"

    connector = await client.get("/connectors", headers=seeded_tenant.auth_headers)
    matching = [c for c in connector.json() if c["id"] == body["id"]][0]
    assert matching["last_test_ok"] is True


async def test_webhook_test_send_failure_recorded(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter, RunResult

    async def fake_send(self, config, credentials, payload, *, operation=None):
        return RunResult(ok=False, response_summary={}, error="connection refused")

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    body = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.post(f"/connectors/{body['id']}/test", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "failed"
    assert run["error"] == "connection refused"


async def test_email_smtp_test_send_uses_aiosmtplib(client, seeded_tenant, monkeypatch):
    import app.connector_adapters as adapters_module

    calls = []

    async def fake_send(message, **kwargs):
        calls.append((message, kwargs))

    monkeypatch.setattr(adapters_module.aiosmtplib, "send", fake_send)

    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={
            "type": "email_smtp",
            "name": "Bookings",
            "config": {"host": "smtp.example.test", "port": 587, "from_email": "bookings@demo.test"},
            "credentials": {"password": "hunter2"},
        },
    )
    connector_id = resp.json()["id"]

    test_resp = await client.post(f"/connectors/{connector_id}/test", headers=seeded_tenant.auth_headers)
    assert test_resp.status_code == 200
    assert test_resp.json()["status"] == "sent"
    assert len(calls) == 1
    assert calls[0][1]["password"] == "hunter2"  # decrypted correctly before use


async def test_sms_non_twilio_provider_fails_cleanly(client, seeded_tenant):
    resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={"type": "sms", "name": "SMS", "config": {"provider": "msg91"}},
    )
    connector_id = resp.json()["id"]
    test_resp = await client.post(f"/connectors/{connector_id}/test", headers=seeded_tenant.auth_headers)
    assert test_resp.status_code == 200
    body = test_resp.json()
    assert body["status"] == "failed"
    assert "isn't implemented yet" in body["error"]


async def test_list_action_runs_filtered_by_call(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter, RunResult

    async def fake_send(self, config, credentials, payload, *, operation=None):
        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    body = await _create_webhook_connector(client, seeded_tenant)
    await client.post(f"/connectors/{body['id']}/test", headers=seeded_tenant.auth_headers)

    all_runs = await client.get("/action-runs", headers=seeded_tenant.auth_headers)
    assert len(all_runs.json()) == 1

    filtered = await client.get(
        "/action-runs", headers=seeded_tenant.auth_headers, params={"call_id": "00000000-0000-0000-0000-000000000099"}
    )
    assert filtered.json() == []


# -- automations ------------------------------------------------------------


async def test_create_automation_requires_own_tenants_connector(client, seeded_tenant, seeded_tenant_2):
    other = await _create_webhook_connector(client, seeded_tenant_2)
    resp = await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "x",
            "trigger_filter": {"status": "completed"},
            "connector_id": other["id"],
            "action_template": {},
        },
    )
    assert resp.status_code == 404


async def test_automation_fires_on_matching_call_completion(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter

    sent_payloads = []

    async def fake_send(self, config, credentials, payload, *, operation=None):
        from app.connector_adapters import RunResult

        sent_payloads.append(payload)
        return RunResult(ok=True, response_summary={"status_code": 200})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector = await _create_webhook_connector(client, seeded_tenant)
    await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Notify on completion",
            "trigger_filter": {"status": "completed"},
            "connector_id": connector["id"],
            "action_template": {"event": "call_completed", "caller": "{{caller_number}}"},
        },
    )

    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={
            "tenant_id": str(seeded_tenant.tenant_id),
            "endpoint_id": str(seeded_tenant.endpoint_id),
            "direction": "inbound",
            "caller_id": "+919876543210",
        },
    )
    call_id = start_resp.json()["call_id"]

    now = datetime.now(UTC).isoformat()
    update_resp = await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "ended_at": now, "status": "completed"},
    )
    assert update_resp.status_code == 204

    assert len(sent_payloads) == 1
    assert sent_payloads[0]["caller"] == "+919876543210"

    runs = await client.get("/action-runs", headers=seeded_tenant.auth_headers, params={"call_id": call_id})
    assert len(runs.json()) == 1
    assert runs.json()[0]["trigger"] == "automation"


async def test_automation_does_not_fire_on_non_matching_status(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter

    call_count = 0

    async def fake_send(self, config, credentials, payload, *, operation=None):
        nonlocal call_count
        call_count += 1
        from app.connector_adapters import RunResult

        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector = await _create_webhook_connector(client, seeded_tenant)
    await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Notify on failure only",
            "trigger_filter": {"status": "failed"},
            "connector_id": connector["id"],
            "action_template": {},
        },
    )

    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "endpoint_id": str(seeded_tenant.endpoint_id), "direction": "inbound"},
    )
    call_id = start_resp.json()["call_id"]
    await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "status": "completed"},
    )

    assert call_count == 0


async def test_disabled_automation_does_not_fire(client, seeded_tenant, monkeypatch):
    from app.connector_adapters import WebhookAdapter

    call_count = 0

    async def fake_send(self, config, credentials, payload, *, operation=None):
        nonlocal call_count
        call_count += 1
        from app.connector_adapters import RunResult

        return RunResult(ok=True, response_summary={})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector = await _create_webhook_connector(client, seeded_tenant)
    create_resp = await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "Disabled",
            "trigger_filter": {"status": "any"},
            "connector_id": connector["id"],
            "action_template": {},
            "enabled": False,
        },
    )
    assert create_resp.json()["enabled"] is False

    start_resp = await client.post(
        "/internal/calls",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "endpoint_id": str(seeded_tenant.endpoint_id), "direction": "inbound"},
    )
    call_id = start_resp.json()["call_id"]
    await client.patch(
        f"/internal/calls/{call_id}",
        headers=SERVICE_HEADERS,
        json={"tenant_id": str(seeded_tenant.tenant_id), "status": "completed"},
    )

    assert call_count == 0


async def test_delete_automation(client, seeded_tenant):
    connector = await _create_webhook_connector(client, seeded_tenant)
    create_resp = await client.post(
        "/automations",
        headers=seeded_tenant.auth_headers,
        json={"name": "x", "trigger_filter": {}, "connector_id": connector["id"], "action_template": {}},
    )
    automation_id = create_resp.json()["id"]
    resp = await client.delete(f"/automations/{automation_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204
    listed = await client.get("/automations", headers=seeded_tenant.auth_headers)
    assert listed.json() == []


# -- Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md) ------


async def _create_database_connector(client, tenant, *, queries=None, **config_overrides):
    config = {
        "provider": "postgres",
        "host": "localhost",
        "port": 5433,
        "database": "intelzo",
        "username": "intelzo_owner",
        "read_only": True,
        "queries": queries
        or [
            {
                "name": "check_availability",
                "sql": "SELECT 1 AS ok WHERE :date IS NOT NULL",
                "params": ["date"],
                "is_write": False,
            }
        ],
    }
    config.update(config_overrides)
    resp = await client.post(
        "/connectors",
        headers=tenant.auth_headers,
        json={"type": "database", "name": "Booking DB", "config": config, "credentials": {"password": "intelzo_dev_only"}},
    )
    return resp


async def test_create_database_connector_succeeds(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    resp = await _create_database_connector(client, seeded_tenant)
    assert resp.status_code == 201
    assert resp.json()["type"] == "database"
    assert resp.json()["credentials_preview"]  # masked password preview, non-empty


async def test_create_database_connector_rejects_malformed_query(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    resp = await _create_database_connector(
        client, seeded_tenant,
        queries=[{"name": "bad", "sql": "DROP TABLE tenants", "params": [], "is_write": True}],
    )
    assert resp.status_code == 422
    assert "DROP" in resp.json()["detail"]


async def test_create_database_connector_rejects_undeclared_bind_param(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    resp = await _create_database_connector(
        client, seeded_tenant,
        queries=[{"name": "q", "sql": "SELECT * FROM rooms WHERE date = :date", "params": [], "is_write": False}],
    )
    assert resp.status_code == 422
    assert "date" in resp.json()["detail"]


async def test_connector_test_run_for_database_connector(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    # `:date::text` (an explicit cast, not just `WHERE :date IS NOT NULL`)
    # gives Postgres enough context to infer the bind parameter's type —
    # asyncpg's own real limitation, not this adapter's: a context-free
    # parameter comparison raises "could not determine data type of
    # parameter $1", caught live while writing this test. A non-date-shaped
    # value here deliberately avoids `_coerce_param_value`'s date/datetime
    # normalization (also caught live: an ISO-date-shaped string bound
    # against an explicit `::text` cast gets coerced to a Python `date`
    # object first, which asyncpg then can't bind as `text` — that
    # heuristic is for the *far* more common "bare `:param` compared
    # against a real date/timestamp column" case `test_db_connector_adapters.py`
    # covers directly, not this generic router-level smoke test).
    created = await _create_database_connector(
        client, seeded_tenant,
        queries=[{"name": "echo", "sql": "SELECT :value::text AS ok", "params": ["value"], "is_write": False}],
    )
    connector_id = created.json()["id"]

    resp = await client.post(
        f"/connectors/{connector_id}/test-run",
        headers=seeded_tenant.auth_headers,
        json={"operation": "echo", "payload": {"value": "hello-world"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["response"]["ok"] == "hello-world"
    assert body["latency_ms"] >= 0
    assert body["action_run_id"]

    # Recorded as a real ActionRun, trigger="test" — same audit trail every
    # other test-send already produces.
    runs = await client.get("/action-runs", headers=seeded_tenant.auth_headers)
    assert any(r["id"] == body["action_run_id"] and r["trigger"] == "test" for r in runs.json())


async def test_connector_test_run_reports_unknown_operation(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    created = await _create_database_connector(client, seeded_tenant)
    connector_id = created.json()["id"]

    resp = await client.post(
        f"/connectors/{connector_id}/test-run",
        headers=seeded_tenant.auth_headers,
        json={"operation": "does_not_exist", "payload": {}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "not found" in body["error"]


async def test_connector_test_run_for_webhook_still_works(client, seeded_tenant, monkeypatch):
    """The new `/test-run` endpoint works for every connector type, not
    just database — exercised here against webhook with a mocked adapter."""
    from app.connector_adapters import RunResult, WebhookAdapter

    async def fake_send(self, config, credentials, payload, *, operation=None):
        return RunResult(ok=True, response_summary={"status_code": 200, "echo": payload})

    monkeypatch.setattr(WebhookAdapter, "send", fake_send)

    connector = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.post(
        f"/connectors/{connector['id']}/test-run",
        headers=seeded_tenant.auth_headers,
        json={"payload": {"hello": "world"}},
    )
    assert resp.status_code == 200
    assert resp.json()["response"]["echo"] == {"hello": "world"}


async def test_get_db_schema_for_database_connector(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    created = await _create_database_connector(client, seeded_tenant)
    connector_id = created.json()["id"]

    resp = await client.get(f"/connectors/{connector_id}/db/schema", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    tables = resp.json()["tables"]
    assert any(t["name"] == "tenants" for t in tables)  # a real table from the actual schema


async def test_get_db_schema_rejects_non_database_connector(client, seeded_tenant):
    connector = await _create_webhook_connector(client, seeded_tenant)
    resp = await client.get(f"/connectors/{connector['id']}/db/schema", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 422


async def test_curl_import_parses_a_pasted_curl_command(client, seeded_tenant):
    resp = await client.post(
        "/connectors/curl-import",
        headers=seeded_tenant.auth_headers,
        json={"command": "curl -X POST https://api.example.test/v1/bookings -H 'Authorization: Bearer tok' -d '{\"room\": \"deluxe\"}'"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["method"] == "POST"
    assert body["url"] == "https://api.example.test/v1/bookings"
    assert body["headers"]["Authorization"] == "Bearer tok"
    assert body["body_mode"] == "json"
    assert body["body"] == {"room": "deluxe"}


async def test_curl_import_rejects_command_with_no_url(client, seeded_tenant):
    resp = await client.post(
        "/connectors/curl-import", headers=seeded_tenant.auth_headers, json={"command": "curl -X GET"}
    )
    assert resp.status_code == 422

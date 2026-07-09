"""Unit tests for the connector adapters themselves (mocked HTTP transport,
no real network) — verifies wire format independent of the connectors
router's CRUD/auth layer, which test_connectors.py covers."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from icalendar import Calendar

from app.connector_adapters import ApiLookupAdapter, EmailSmtpAdapter, SmsAdapter, WebhookAdapter, WhatsAppAdapter

pytestmark = pytest.mark.asyncio

_RealAsyncClient = httpx.AsyncClient


def _patch_async_client(monkeypatch, handler):
    """Redirects every `httpx.AsyncClient(...)` construction the adapters do
    to a mocked transport, without infinite-recursing into the patched
    reference (the replacement must close over the *original* class, not
    look `httpx.AsyncClient` back up after it's been patched)."""

    def factory(**kwargs):
        return _RealAsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


async def test_webhook_adapter_signs_payload_with_hmac(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = request.content
        return httpx.Response(200, text="ok")

    _patch_async_client(monkeypatch, handler)

    adapter = WebhookAdapter()
    result = await adapter.send(
        {"url": "https://example.test/hook"}, {"secret": "topsecret"}, {"event": "test"}
    )
    assert result.ok
    body = captured["body"]
    expected_sig = hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()
    assert captured["headers"]["X-Intelzo-Signature"] == f"sha256={expected_sig}"


async def test_webhook_adapter_no_secret_no_signature_header(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        return httpx.Response(204)

    _patch_async_client(monkeypatch, handler)

    adapter = WebhookAdapter()
    result = await adapter.send({"url": "https://example.test/hook"}, {}, {"event": "test"})
    assert result.ok
    assert "X-Intelzo-Signature" not in captured["headers"]


async def test_webhook_adapter_reports_http_error_status(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    _patch_async_client(monkeypatch, handler)

    adapter = WebhookAdapter()
    result = await adapter.send({"url": "https://example.test/hook"}, {}, {"event": "test"})
    assert not result.ok
    assert result.response_summary["status_code"] == 500


async def test_sms_adapter_twilio_sends_basic_auth_and_form_body(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = request.content.decode()
        captured["url"] = str(request.url)
        return httpx.Response(201, json={"sid": "SM123"})

    _patch_async_client(monkeypatch, handler)

    adapter = SmsAdapter()
    result = await adapter.send(
        {"provider": "twilio", "account_sid": "AC123", "from_number": "+10000000000"},
        {"auth_token": "secrettoken"},
        {"to": "+919876543210", "message": "hi"},
    )
    assert result.ok
    assert "AC123" in captured["url"]
    assert "Authorization" in captured["headers"]
    assert "To=%2B919876543210" in captured["body"] or "To=+919876543210" in captured["body"]


async def test_sms_adapter_unsupported_provider_fails_without_network_call():
    adapter = SmsAdapter()
    result = await adapter.send({"provider": "msg91"}, {}, {"to": "+91", "message": "hi"})
    assert not result.ok
    assert "isn't implemented yet" in result.error


async def test_whatsapp_adapter_sends_bearer_and_text_body(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    _patch_async_client(monkeypatch, handler)

    adapter = WhatsAppAdapter()
    result = await adapter.send(
        {"phone_number_id": "1234567890"}, {"access_token": "tok"}, {"to": "+919876543210", "message": "hi"}
    )
    assert result.ok
    assert captured["headers"]["Authorization"] == "Bearer tok"
    assert captured["json"]["to"] == "+919876543210"
    assert captured["json"]["text"]["body"] == "hi"


async def test_sms_adapter_plivo_sends_basic_auth_and_json_body(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["json"] = json.loads(request.content)
        captured["url"] = str(request.url)
        return httpx.Response(202, json={"message_uuid": ["abc"], "api_id": "xyz"})

    _patch_async_client(monkeypatch, handler)

    adapter = SmsAdapter()
    result = await adapter.send(
        {"provider": "plivo", "auth_id": "MAXXXX", "from_number": "+910000000000"},
        {"auth_token": "secrettoken"},
        {"to": "+919876543210", "message": "hi"},
    )
    assert result.ok
    assert "MAXXXX" in captured["url"]
    assert "Authorization" in captured["headers"]
    assert captured["json"] == {"src": "+910000000000", "dst": "+919876543210", "text": "hi"}


async def test_whatsapp_adapter_plivo_sends_basic_auth_and_whatsapp_type(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["json"] = json.loads(request.content)
        captured["url"] = str(request.url)
        return httpx.Response(202, json={"message_uuid": ["abc"]})

    _patch_async_client(monkeypatch, handler)

    adapter = WhatsAppAdapter()
    result = await adapter.send(
        {"provider": "plivo", "auth_id": "MAXXXX", "from_number": "+910000000000"},
        {"auth_token": "secrettoken"},
        {"to": "+919876543210", "message": "hi"},
    )
    assert result.ok
    assert "MAXXXX" in captured["url"]
    assert "Authorization" in captured["headers"]
    assert captured["json"] == {
        "src": "+910000000000",
        "dst": "+919876543210",
        "type": "whatsapp",
        "text": "hi",
    }


async def test_whatsapp_adapter_defaults_to_meta_cloud_when_provider_unset(monkeypatch):
    """Backward compatibility: connectors created before Phase 4 have no
    `provider` key in their config at all."""
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    _patch_async_client(monkeypatch, handler)

    adapter = WhatsAppAdapter()
    result = await adapter.send(
        {"phone_number_id": "1234567890"}, {"access_token": "tok"}, {"to": "+919876543210", "message": "hi"}
    )
    assert result.ok
    assert "graph.facebook.com" in captured["url"]


async def test_email_smtp_adapter_builds_message_and_calls_aiosmtplib(monkeypatch):
    import app.connector_adapters as adapters_module

    captured = {}

    async def fake_send(message, **kwargs):
        captured["message"] = message
        captured["kwargs"] = kwargs

    monkeypatch.setattr(adapters_module.aiosmtplib, "send", fake_send)

    adapter = EmailSmtpAdapter()
    result = await adapter.send(
        {"host": "smtp.test", "port": 587, "from_email": "a@test.com", "from_name": "Intelzo"},
        {"password": "pw"},
        {"to": "b@test.com", "subject": "Hi", "body": "hello there"},
    )
    assert result.ok
    assert captured["kwargs"]["hostname"] == "smtp.test"
    assert captured["kwargs"]["password"] == "pw"
    assert captured["message"]["To"] == "b@test.com"
    assert captured["message"]["Subject"] == "Hi"


async def test_email_smtp_adapter_reports_failure_on_smtp_exception(monkeypatch):
    import aiosmtplib

    import app.connector_adapters as adapters_module

    async def fake_send(message, **kwargs):
        raise aiosmtplib.SMTPConnectError("connection refused")

    monkeypatch.setattr(adapters_module.aiosmtplib, "send", fake_send)

    adapter = EmailSmtpAdapter()
    result = await adapter.send(
        {"host": "smtp.test", "port": 587, "from_email": "a@test.com"},
        {},
        {"to": "b@test.com", "subject": "Hi", "body": "hello"},
    )
    assert not result.ok
    assert result.error


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


async def test_email_smtp_adapter_attaches_real_ics_calendar_invite(monkeypatch):
    """A real calendar file, parsed back and asserted — not just "didn't
    crash" (phase doc §11's own testing bar)."""
    import app.connector_adapters as adapters_module

    captured = {}

    async def fake_send(message, **kwargs):
        captured["message"] = message

    monkeypatch.setattr(adapters_module.aiosmtplib, "send", fake_send)

    adapter = EmailSmtpAdapter()
    result = await adapter.send(
        {"host": "smtp.test", "port": 587, "from_email": "a@test.com"},
        {},
        {
            "to": "customer@test.com",
            "subject": "Your trial class is booked",
            "body": "See attached invite.",
            "calendar_invite": {
                "summary": "Chess trial class",
                "start": "2026-08-20T10:00:00",
                "end": "2026-08-20T11:00:00",
                "location": "Downtown Chess Academy",
                "description": "Bring your own set if you have one.",
            },
        },
    )
    assert result.ok
    attachments = list(captured["message"].iter_attachments())
    assert len(attachments) == 1
    ics_bytes = attachments[0].get_payload(decode=True)
    parsed = Calendar.from_ical(ics_bytes)
    events = [c for c in parsed.walk() if c.name == "VEVENT"]
    assert len(events) == 1
    assert str(events[0]["summary"]) == "Chess trial class"
    assert str(events[0]["location"]) == "Downtown Chess Academy"


async def test_email_smtp_adapter_rejects_invalid_calendar_invite_payload():
    adapter = EmailSmtpAdapter()
    result = await adapter.send(
        {"host": "smtp.test", "port": 587, "from_email": "a@test.com"},
        {},
        {"to": "b@test.com", "subject": "x", "body": "x", "calendar_invite": {"summary": "missing dates"}},
    )
    assert not result.ok
    assert "invalid calendar_invite" in result.error


async def test_email_smtp_adapter_without_calendar_invite_sends_no_attachment(monkeypatch):
    import app.connector_adapters as adapters_module

    captured = {}

    async def fake_send(message, **kwargs):
        captured["message"] = message

    monkeypatch.setattr(adapters_module.aiosmtplib, "send", fake_send)

    adapter = EmailSmtpAdapter()
    result = await adapter.send(
        {"host": "smtp.test", "port": 587, "from_email": "a@test.com"},
        {},
        {"to": "b@test.com", "subject": "x", "body": "plain email"},
    )
    assert result.ok
    assert list(captured["message"].iter_attachments()) == []


async def test_api_lookup_adapter_get_with_api_key_header(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"available": True, "rate": 4500})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    result = await adapter.send(
        {"url": "https://pms.example.test/availability", "method": "GET", "auth_type": "api_key", "auth_header": "X-API-Key"},
        {"api_key": "secret123"},
        {"date": "2026-08-20", "adults": 2},
    )
    assert result.ok
    assert result.response_summary == {"available": True, "rate": 4500}
    assert captured["headers"]["x-api-key"] == "secret123"
    assert "date=2026-08-20" in captured["url"]


async def test_api_lookup_adapter_post_with_bearer_token(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"ok": True})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    result = await adapter.send(
        {"url": "https://api.example.test/check", "method": "POST", "auth_type": "bearer"},
        {"token": "tok_abc"},
        {"date": "2026-08-20"},
    )
    assert result.ok
    assert captured["headers"]["authorization"] == "Bearer tok_abc"
    assert captured["json"] == {"date": "2026-08-20"}


async def test_api_lookup_adapter_basic_auth(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        return httpx.Response(200, json={})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    result = await adapter.send(
        {"url": "https://api.example.test/check", "method": "GET", "auth_type": "basic"},
        {"username": "u", "password": "p"},
        {},
    )
    assert result.ok
    assert "authorization" in captured["headers"]


async def test_api_lookup_adapter_reports_http_error_status(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="down")

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    result = await adapter.send({"url": "https://api.example.test/check"}, {}, {})
    assert not result.ok
    assert "503" in result.error


async def test_api_lookup_adapter_non_json_response_does_not_crash(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    result = await adapter.send({"url": "https://api.example.test/check"}, {}, {})
    assert result.ok
    assert result.response_summary == {}


# -- Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3) --


async def test_api_lookup_adapter_operations_path_templating_and_query_rows(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"available": True})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {
        "base_url": "https://pms.example.test",
        "operations": [
            {
                "name": "check_availability",
                "method": "GET",
                "path": "/v1/rooms/{{room_type}}/availability",
                "query": [{"key": "date", "value": "{{date}}"}],
            }
        ],
    }
    result = await adapter.send(config, {}, {"room_type": "deluxe", "date": "2026-08-20"}, operation="check_availability")
    assert result.ok
    assert "/v1/rooms/deluxe/availability" in captured["url"]
    assert "date=2026-08-20" in captured["url"]


async def test_api_lookup_adapter_operation_not_found_reports_clean_error():
    adapter = ApiLookupAdapter()
    config = {"base_url": "https://pms.example.test", "operations": [{"name": "a", "url": "https://x.test"}, {"name": "b", "url": "https://y.test"}]}
    result = await adapter.send(config, {}, {}, operation="does_not_exist")
    assert not result.ok
    assert "not found" in result.error


async def test_api_lookup_adapter_query_param_api_key_auth(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {"url": "https://api.example.test/check", "auth": {"type": "api_key", "in": "query", "key_name": "api_key"}}
    result = await adapter.send(config, {"api_key": "secret123"}, {})
    assert result.ok
    assert "api_key=secret123" in captured["url"]


async def test_api_lookup_adapter_json_body_mode_templates_nested_dict(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"ok": True})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {
        "operations": [
            {
                "name": "book",
                "method": "POST",
                "url": "https://pms.example.test/bookings",
                "body_mode": "json",
                "body": {"guest": {"name": "{{customer_name}}"}, "nights": 2},
            }
        ]
    }
    result = await adapter.send(config, {}, {"customer_name": "Arjun"}, operation="book")
    assert result.ok
    assert captured["json"] == {"guest": {"name": "Arjun"}, "nights": 2}


async def test_api_lookup_adapter_retries_on_5xx_then_succeeds(monkeypatch):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 2:
            return httpx.Response(503, text="down")
        return httpx.Response(200, json={"ok": True})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {"url": "https://api.example.test/check", "operations": [{"name": "default", "url": "https://api.example.test/check", "retry": {"attempts": 3, "backoff_seconds": 0}}]}
    result = await adapter.send(config, {}, {})
    assert result.ok
    assert attempts["n"] == 2


async def test_api_lookup_adapter_never_retries_on_4xx(monkeypatch):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(404, text="not found")

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {"operations": [{"name": "default", "url": "https://api.example.test/check", "retry": {"attempts": 3, "backoff_seconds": 0}}]}
    result = await adapter.send(config, {}, {})
    assert not result.ok
    assert attempts["n"] == 1


async def test_api_lookup_adapter_blocks_ssrf_to_loopback(monkeypatch):
    from app.settings import settings

    # Forced False regardless of a developer's own local .env.local override
    # (see test_egress_guard.py's identical note).
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    adapter = ApiLookupAdapter()
    result = await adapter.send({"url": "https://127.0.0.1:9999/internal"}, {}, {})
    assert not result.ok
    assert "loopback/private-network" in result.error


async def test_api_lookup_adapter_oauth2_fetches_and_caches_token(monkeypatch):
    """Uses the real dev Redis (already required by every other test in this
    suite via conftest's autouse `_clean_db` flush) rather than mocking the
    cache — verifies the token is actually cached, not just that `.set` was
    called with some arguments."""
    token_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/token"):
            token_calls["n"] += 1
            return httpx.Response(200, json={"access_token": "tok_abc", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer tok_abc"
        return httpx.Response(200, json={"ok": True})

    _patch_async_client(monkeypatch, handler)

    adapter = ApiLookupAdapter()
    config = {
        "url": "https://api.example.test/check",
        "auth": {"type": "oauth2_client_credentials", "token_url": "https://auth.example.test/token"},
    }
    result = await adapter.send(config, {"client_id": "cid", "client_secret": "sec"}, {})
    assert result.ok
    assert token_calls["n"] == 1

    # Second call with the same client reuses the cached token — no second
    # token request.
    result2 = await adapter.send(config, {"client_id": "cid", "client_secret": "sec"}, {})
    assert result2.ok
    assert token_calls["n"] == 1

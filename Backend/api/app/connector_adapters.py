"""Connector adapters (Phase 3.4, document/Phases/phase-3.4-connectors-and-actions.md
§2/§6; Plivo providers added Phase 4, document/Phases/phase-4-telephony-and-sip.md
§5; `api_lookup` added Phase 7,
document/Phases/phase-7-live-workflow-execution-and-actions.md §4; `api_lookup`
operations/OAuth2/retries and the new `database` type added Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §3/§4) — one small
class per connector type, a single `send(config, credentials, payload,
*, operation=None)` interface. Real, working implementations for `webhook`
and `email_smtp` (both fully self-hosted-testable: any HTTP endpoint, any
SMTP server). `sms`/`whatsapp` talk to external networks by nature (the
tenant's own SMS aggregator / Meta's or Plivo's WhatsApp API) — wire formats
are implemented against each provider's stable public API shape but are
**not live-verified this session** (no test account credentials); see the
phase-3.4/4 docs' status notes.

`operation` is additive to every adapter's signature (Phase 8): it selects
which of a connector's named operations (API) or saved queries (database)
to run; every adapter except `ApiLookupAdapter`/`DatabaseAdapter` ignores it
— those connector types only ever had one implicit request/query anyway.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from typing import Any

import aiosmtplib
import httpx
from datetime import datetime
from email.message import EmailMessage

from icalendar import Calendar, Event
from intelzo_flow_engine import render_template

from .connector_types import ConnectorAdapter, RunResult
# Phase 8 §4: the `database` connector type lives in its own module (real DB
# drivers, SQL-guard, schema introspection — a different shape of concern
# than the HTTP-based adapters below), imported here just to register it in
# `ADAPTERS` — see db_connector_adapters.py's own docstring for why
# Postgres/MySQL only this pass. No circularity: both this module and
# db_connector_adapters.py depend only on connector_types.py, not on each
# other, so import order never matters.
from .db_connector_adapters import DatabaseAdapter
from .egress_guard import EgressBlockedError, assert_url_allowed
from .redis_client import redis


class WebhookAdapter:
    """POST an arbitrary JSON payload to a tenant-configured URL, HMAC-signed
    if a secret is configured — the universal adapter for anything without a
    native connector yet (JIRA, Zoho, Sheets, a tenant's own backend, ...)."""

    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult:
        url = config["url"]
        try:
            await assert_url_allowed(url)
        except EgressBlockedError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

        method = config.get("method", "POST").upper()
        headers = dict(config.get("headers", {}))
        body = json.dumps(payload).encode("utf-8")

        secret = credentials.get("secret")
        if secret:
            signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
            headers["X-Intelzo-Signature"] = f"sha256={signature}"
        headers.setdefault("Content-Type", "application/json")

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.request(method, url, content=body, headers=headers)
            ok = 200 <= resp.status_code < 300
            return RunResult(
                ok=ok,
                response_summary={"status_code": resp.status_code, "body": resp.text[:2000]},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        except httpx.HTTPError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))


def _build_ics(invite: dict[str, Any]) -> bytes:
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §5): a real `.ics` calendar file from a booking's templated fields — no
    OAuth, no vendor calendar API. Every mainstream mail client (Gmail,
    Outlook, Apple Mail) already renders a `.ics` attachment as an
    "Add to calendar" prompt, which is the whole reason this is the default
    confirmation step rather than a `calendar_api` connector."""
    cal = Calendar()
    cal.add("prodid", "-//Intelzo//Call Flow Booking//EN")
    cal.add("version", "2.0")
    cal.add("method", "REQUEST")

    event = Event()
    event.add("summary", invite["summary"])
    event.add("dtstart", datetime.fromisoformat(invite["start"]))
    event.add("dtend", datetime.fromisoformat(invite["end"]))
    event.add("dtstamp", datetime.now())
    event.add("uid", invite.get("uid") or f"{hash(invite['summary'])}-{invite['start']}@intelzo.in")
    if invite.get("location"):
        event.add("location", invite["location"])
    if invite.get("description"):
        event.add("description", invite["description"])
    cal.add_component(event)
    return cal.to_ical()


class EmailSmtpAdapter:
    """Real SMTP send via `aiosmtplib` — works against any SMTP server the
    tenant points it at (their own Postfix, corporate mail, a self-hosted
    MailHog-style catcher for testing), no managed email API dependency.
    A `calendar_invite` payload field (Phase 7 §5) attaches a real `.ics`
    file built from the booking's templated summary/start/end/location —
    additive to the existing plain-email shape, not a new connector type."""

    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult:
        message = EmailMessage()
        message["From"] = f"{config.get('from_name', '')} <{config['from_email']}>".strip()
        message["To"] = payload["to"]
        if payload.get("cc"):
            message["Cc"] = payload["cc"]
        message["Subject"] = payload.get("subject", "")
        message.set_content(payload.get("body", ""))

        calendar_invite = payload.get("calendar_invite")
        if calendar_invite:
            try:
                ics_bytes = _build_ics(calendar_invite)
            except (KeyError, ValueError) as exc:
                return RunResult(ok=False, response_summary={}, error=f"invalid calendar_invite payload: {exc}")
            message.add_attachment(
                ics_bytes,
                maintype="text",
                subtype="calendar",
                filename="invite.ics",
                params={"method": "REQUEST", "name": "invite.ics"},
            )

        try:
            await aiosmtplib.send(
                message,
                hostname=config["host"],
                port=int(config.get("port", 587)),
                username=config.get("username") or None,
                password=credentials.get("password") or None,
                use_tls=bool(config.get("use_tls", False)),
                start_tls=not bool(config.get("use_tls", False)) if config.get("start_tls", True) else False,
            )
            return RunResult(ok=True, response_summary={"to": payload["to"], "subject": payload.get("subject", "")})
        except (aiosmtplib.SMTPException, OSError) as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))


class SmsAdapter:
    """SMS via the tenant's own aggregator account. Twilio and Plivo (Phase
    4 — document/Phases/phase-4-telephony-and-sip.md §5, the same account a
    tenant already uses for voice) are implemented; other providers raise
    clearly rather than silently sending a malformed request — see the
    phase-3.4/4 docs' status notes."""

    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult:
        provider = config.get("provider")
        if provider == "twilio":
            return await self._send_twilio(config, credentials, payload)
        if provider == "plivo":
            return await self._send_plivo(config, credentials, payload)
        return RunResult(
            ok=False,
            response_summary={},
            error=f"SMS provider '{provider}' isn't implemented yet — only 'twilio'/'plivo' are wired",
        )

    async def _send_twilio(self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any]) -> RunResult:
        account_sid = config["account_sid"]
        auth_token = credentials.get("auth_token", "")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        data = {"To": payload["to"], "From": config["from_number"], "Body": payload.get("message", "")}

        try:
            async with httpx.AsyncClient(timeout=10.0, auth=(account_sid, auth_token)) as client:
                resp = await client.post(url, data=data)
            ok = 200 <= resp.status_code < 300
            return RunResult(
                ok=ok,
                response_summary={"status_code": resp.status_code, "body": resp.text[:2000]},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        except httpx.HTTPError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

    async def _send_plivo(self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any]) -> RunResult:
        auth_id = config["auth_id"]
        auth_token = credentials.get("auth_token", "")
        url = f"https://api.plivo.com/v1/Account/{auth_id}/Message/"
        body = {"src": config["from_number"], "dst": payload["to"], "text": payload.get("message", "")}

        try:
            async with httpx.AsyncClient(timeout=10.0, auth=(auth_id, auth_token)) as client:
                resp = await client.post(url, json=body)
            ok = 200 <= resp.status_code < 300
            return RunResult(
                ok=ok,
                response_summary={"status_code": resp.status_code, "body": resp.text[:2000]},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        except httpx.HTTPError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))


class WhatsAppAdapter:
    """Meta WhatsApp Cloud API (direct) or Plivo's WhatsApp Business API
    (Phase 4 — document/Phases/phase-4-telephony-and-sip.md §5, same account
    as a tenant's Plivo voice/SMS) — session messages only this phase (valid
    within Meta's 24h customer-service window, which covers "message the
    caller who just called"). Template messages (needed for out-of-window
    sends like alerting the owner) aren't implemented — see status note.
    `provider` defaults to `meta_cloud` for backward compatibility with
    connectors created before Phase 4."""

    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult:
        provider = config.get("provider", "meta_cloud")
        if provider == "plivo":
            return await self._send_plivo(config, credentials, payload)
        return await self._send_meta_cloud(config, credentials, payload)

    async def _send_meta_cloud(self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any]) -> RunResult:
        phone_number_id = config["phone_number_id"]
        token = credentials.get("access_token", "")
        url = f"https://graph.facebook.com/v20.0/{phone_number_id}/messages"
        body = {
            "messaging_product": "whatsapp",
            "to": payload["to"],
            "type": "text",
            "text": {"body": payload.get("message", "")},
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json=body, headers=headers)
            ok = 200 <= resp.status_code < 300
            return RunResult(
                ok=ok,
                response_summary={"status_code": resp.status_code, "body": resp.text[:2000]},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        except httpx.HTTPError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

    async def _send_plivo(self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any]) -> RunResult:
        auth_id = config["auth_id"]
        auth_token = credentials.get("auth_token", "")
        url = f"https://api.plivo.com/v1/Account/{auth_id}/Message/"
        body = {
            "src": config["from_number"],
            "dst": payload["to"],
            "type": "whatsapp",
            "text": payload.get("message", ""),
        }

        try:
            async with httpx.AsyncClient(timeout=10.0, auth=(auth_id, auth_token)) as client:
                resp = await client.post(url, json=body)
            ok = 200 <= resp.status_code < 300
            return RunResult(
                ok=ok,
                response_summary={"status_code": resp.status_code, "body": resp.text[:2000]},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        except httpx.HTTPError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))


class OAuth2TokenError(RuntimeError):
    pass


def _normalize_operations(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Phase 8 §3a: a connector with an `operations` list uses it as-is; a
    connector with none (every connector created before Phase 8) is treated
    as having exactly one implicit operation carrying its old flat
    url/method/headers/timeout fields — so every pre-Phase-8 Lookup node
    (which only ever passes `operation="default"`, the schema's new
    default) keeps hitting the exact same request it always did."""
    operations = config.get("operations")
    if operations:
        return operations
    return [
        {
            "name": "default",
            "method": config.get("method", "GET"),
            "url": config.get("url"),
            "headers": config.get("headers", {}),
            "timeout_seconds": config.get("timeout_seconds", 5.0),
        }
    ]


def _render_deep(obj: Any, variables: dict[str, Any]) -> Any:
    if isinstance(obj, str):
        return render_template(obj, variables)
    if isinstance(obj, dict):
        return {k: _render_deep(v, variables) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_render_deep(v, variables) for v in obj]
    return obj


async def _get_oauth2_token(auth_cfg: dict[str, Any], credentials: dict[str, Any]) -> str:
    """Phase 8 §3b: client-credentials OAuth2 — the mode Zoho/Salesforce-class
    tenant systems need. Token cached in Redis per (token_url, client_id),
    refreshed a little before its own declared expiry; never persisted to
    Postgres, same "credentials never round-trip" posture as everything
    else in this module."""
    token_url = auth_cfg.get("token_url", "")
    if not token_url:
        raise OAuth2TokenError("oauth2_client_credentials auth has no token_url configured")
    client_id = credentials.get("client_id", "")
    client_secret = credentials.get("client_secret", "")
    scope = auth_cfg.get("scope", "")

    cache_key = "oauth2_token:" + hashlib.sha256(f"{token_url}:{client_id}".encode()).hexdigest()
    cached = await redis.get(cache_key)
    if cached:
        return cached

    try:
        await assert_url_allowed(token_url)
    except EgressBlockedError as exc:
        raise OAuth2TokenError(str(exc)) from exc

    data = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}
    if scope:
        data["scope"] = scope
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(token_url, data=data)
        resp.raise_for_status()
        body = resp.json()
        token = str(body["access_token"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise OAuth2TokenError(f"couldn't obtain OAuth2 token: {exc}") from exc

    expires_in = int(body.get("expires_in", 3600))
    await redis.set(cache_key, token, ex=max(30, expires_in - 30))
    return token


async def _resolve_auth(
    config: dict[str, Any], credentials: dict[str, Any]
) -> tuple[tuple[str, str] | None, dict[str, str], dict[str, str]]:
    """Returns `(httpx_basic_auth, extra_headers, extra_query_params)`.
    Reads the new nested `config["auth"]` shape first, falling back to the
    legacy flat `auth_type`/`auth_header` fields — every pre-Phase-8
    connector has only the flat fields, so it resolves identically."""
    auth_cfg = config.get("auth") if isinstance(config.get("auth"), dict) else {}
    auth_type = auth_cfg.get("type") or config.get("auth_type", "none")

    if auth_type == "api_key":
        auth_in = auth_cfg.get("in") or config.get("auth_in", "header")
        key_name = auth_cfg.get("key_name") or config.get("auth_header", "X-API-Key")
        value = credentials.get("api_key", "")
        if auth_in == "query":
            return None, {}, {key_name: value}
        return None, {key_name: value}, {}
    if auth_type == "bearer":
        return None, {"Authorization": f"Bearer {credentials.get('token', '')}"}, {}
    if auth_type == "basic":
        return (credentials.get("username", ""), credentials.get("password", "")), {}, {}
    if auth_type == "oauth2_client_credentials":
        token = await _get_oauth2_token(auth_cfg, credentials)
        return None, {"Authorization": f"Bearer {token}"}, {}
    return None, {}, {}


class ApiLookupAdapter:
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §4), deepened Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §3): the real-time API Lookup node's connector — GET/POST/PUT/PATCH/DELETE
    a tenant's own system (a PMS, a booking API, anything) and hand the
    parsed JSON response back in `response_summary`. A connector's config
    may declare a Postman-style `operations` list (named, independently
    templated request shapes) or the original single flat url/method/
    headers shape — `_normalize_operations` reconciles both into one code
    path so every pre-Phase-8 connector keeps behaving byte-for-byte
    identically. The hard per-call timeout (the node's own
    `timeout_seconds`) is enforced by the caller wrapping this in
    `asyncio.wait_for`, not here — this adapter's own per-operation
    `timeout_seconds` is just a sane per-request default; `retry` is a
    second, independent knob (5xx/network-error only, never on a 4xx)."""

    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult:
        operations = _normalize_operations(config)
        op_name = operation or "default"
        op = next((o for o in operations if o.get("name") == op_name), None)
        if op is None:
            return RunResult(ok=False, response_summary={}, error=f"operation '{op_name}' not found on this connector")

        base_url = config.get("base_url", "")
        raw_url = op.get("url") or f"{base_url}{op.get('path', '')}"
        if not raw_url:
            return RunResult(ok=False, response_summary={}, error="operation has no url/path configured")
        url = render_template(raw_url, payload)

        try:
            await assert_url_allowed(url)
        except EgressBlockedError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))

        method = str(op.get("method", "GET")).upper()
        headers = {
            k: render_template(str(v), payload)
            for k, v in {**config.get("default_headers", {}), **op.get("headers", {})}.items()
        }

        try:
            auth, auth_headers, auth_query = await _resolve_auth(config, credentials)
        except OAuth2TokenError as exc:
            return RunResult(ok=False, response_summary={}, error=str(exc))
        headers.update(auth_headers)

        has_query_template = bool(op.get("query"))
        has_body_template = op.get("body_mode", "none") != "none"

        query_params: dict[str, Any] = dict(auth_query)
        if has_query_template:
            for row in op["query"]:
                key = render_template(str(row.get("key", "")), payload)
                if key:
                    query_params[key] = render_template(str(row.get("value", "")), payload)
        elif method == "GET" and not has_body_template:
            query_params.update(payload)  # legacy behavior: whole payload as query params

        json_body: Any = None
        form_body: dict[str, str] | None = None
        raw_body: bytes | None = None
        if has_body_template:
            mode = op["body_mode"]
            if mode == "json":
                json_body = _render_deep(op.get("body", {}), payload)
            elif mode == "form":
                form_body = {k: render_template(str(v), payload) for k, v in op.get("body", {}).items()}
            elif mode == "raw":
                raw_body = render_template(str(op.get("body_raw", "")), payload).encode("utf-8")
        elif method != "GET":
            json_body = payload  # legacy behavior: whole payload as JSON body

        retry_cfg = op.get("retry") if isinstance(op.get("retry"), dict) else {}
        attempts = max(1, int(retry_cfg.get("attempts", 1)))
        backoff = float(retry_cfg.get("backoff_seconds", 1.0))
        timeout = float(op.get("timeout_seconds", config.get("timeout_seconds", 5.0)))

        last_error = "request failed"
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.request(
                        method, url, params=query_params or None, json=json_body, data=form_body,
                        content=raw_body, headers=headers, auth=auth,
                    )
            except httpx.HTTPError as exc:
                last_error = str(exc)
                if attempt < attempts - 1:
                    await asyncio.sleep(backoff)
                    continue
                return RunResult(ok=False, response_summary={}, error=last_error)

            if resp.status_code >= 500 and attempt < attempts - 1:
                last_error = f"HTTP {resp.status_code}"
                await asyncio.sleep(backoff)
                continue

            ok = 200 <= resp.status_code < 300
            try:
                body = resp.json()
            except ValueError:
                body = {}
            return RunResult(
                ok=ok,
                response_summary=body if isinstance(body, dict) else {"_raw": body},
                error=None if ok else f"HTTP {resp.status_code}",
            )
        return RunResult(ok=False, response_summary={}, error=last_error)


ADAPTERS: dict[str, ConnectorAdapter] = {
    "webhook": WebhookAdapter(),
    "email_smtp": EmailSmtpAdapter(),
    "sms": SmsAdapter(),
    "whatsapp": WhatsAppAdapter(),
    "api_lookup": ApiLookupAdapter(),
    "database": DatabaseAdapter(),
}

"""Connectors & Actions (Phase 3.4, document/Phases/phase-3.4-connectors-and-actions.md):
tenant-configured integrations (email/SMS/WhatsApp/webhook), the run log for
every dispatch, and post-call automation rules.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..audit import record_audit_event
from ..connector_adapters import ADAPTERS
from ..crypto import decrypt_credentials, encrypt_credentials
from ..curl_import import CurlParseError, parse_curl
from ..db_connector_adapters import introspect_schema
from ..models import ActionRun, Automation, Connector
from ..redis_client import redis
from ..schemas import (
    ActionRunOut,
    AutomationIn,
    AutomationOut,
    ConnectorIn,
    ConnectorOut,
    ConnectorTestRunIn,
    ConnectorTestRunOut,
    CurlImportIn,
    CurlImportOut,
    DbSchemaOut,
)
from ..settings import settings
from ..sql_guard import SqlGuardError, validate_bind_params, validate_saved_query

router = APIRouter(tags=["connectors"])

_VALID_TYPES = {"webhook", "email_smtp", "sms", "whatsapp", "api_lookup", "database"}
# whatsapp lists both fields — Meta Cloud (the default provider) uses
# access_token, Plivo (Phase 4) uses auth_token like its sms/voice APIs;
# only one is ever actually present for a given connector's credentials.
# api_lookup (Phase 7) lists all three auth-mode fields for the same
# reason — only whichever one matches the connector's config.auth_type is
# ever actually present. api_lookup also gains oauth2 client-id/secret
# fields (Phase 8); database's is just its DB user's password.
_PREVIEW_FIELDS = {
    "webhook": ["secret"],
    "email_smtp": ["password"],
    "sms": ["auth_token"],
    "whatsapp": ["access_token", "auth_token"],
    "api_lookup": ["api_key", "token", "password", "client_secret"],
    "database": ["password"],
}

_TEST_PAYLOADS = {
    "webhook": {"event": "test", "message": "This is a test event from Intelzo."},
    "email_smtp": {"to": None, "subject": "Intelzo test email", "body": "This is a test email from Intelzo."},
    "sms": {"to": None, "message": "This is a test SMS from Intelzo."},
    "whatsapp": {"to": None, "message": "This is a test WhatsApp message from Intelzo."},
    "api_lookup": {},
    "database": {},
}


def _validate_database_config(config: dict) -> None:
    """Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §4c): reject a malformed/unsafe saved query at save time, not just at
    execute time — a flow author gets a clear 422 while building the
    connector instead of discovering it live against a call."""
    for q in config.get("queries", []):
        try:
            sql = validate_saved_query(
                q.get("sql", ""),
                is_write=bool(q.get("is_write", False)),
                allow_writes=bool(config.get("allow_writes", False)),
            )
            validate_bind_params(sql, q.get("params", []))
        except SqlGuardError as exc:
            raise HTTPException(status_code=422, detail=f"query '{q.get('name', '?')}': {exc}") from exc


def _credential_preview(type_: str, credentials: dict | None) -> str:
    if not credentials:
        return ""
    for field in _PREVIEW_FIELDS.get(type_, []):
        value = credentials.get(field)
        if value:
            return f"…{str(value)[-4:]}"
    return ""


@router.get("/connectors", response_model=list[ConnectorOut])
async def list_connectors(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[Connector]:
    result = await db.execute(select(Connector).where(Connector.tenant_id == uuid.UUID(user.tenant_id)))
    return list(result.scalars().all())


@router.post("/connectors", response_model=ConnectorOut, status_code=201)
async def create_connector(
    body: ConnectorIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Connector:
    if body.type not in _VALID_TYPES:
        raise HTTPException(status_code=422, detail=f"unknown connector type '{body.type}'")
    if body.type == "database":
        _validate_database_config(body.config)
    if body.credentials and not settings.credentials_encryption_key:
        raise HTTPException(status_code=501, detail="credential encryption is not configured for this deployment")

    connector = Connector(
        tenant_id=uuid.UUID(user.tenant_id),
        type=body.type,
        name=body.name,
        config=body.config,
        credentials_encrypted=encrypt_credentials(_dump(body.credentials)) if body.credentials else None,
        credentials_preview=_credential_preview(body.type, body.credentials),
    )
    db.add(connector)
    await db.flush()
    await db.refresh(connector)
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="connector.created",
        target_type="connector",
        target_id=str(connector.id),
        metadata={"type": connector.type, "name": connector.name, "has_credentials": bool(body.credentials)},
    )
    return connector


@router.patch("/connectors/{connector_id}", response_model=ConnectorOut)
async def update_connector(
    connector_id: uuid.UUID,
    body: ConnectorIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Connector:
    connector = await _get_or_404(db, connector_id, user)
    if body.type == "database":
        _validate_database_config(body.config)
    connector.name = body.name
    connector.config = body.config
    credentials_changed = bool(body.credentials)
    if body.credentials:
        if not settings.credentials_encryption_key:
            raise HTTPException(status_code=501, detail="credential encryption is not configured for this deployment")
        connector.credentials_encrypted = encrypt_credentials(_dump(body.credentials))
        connector.credentials_preview = _credential_preview(body.type, body.credentials)
    await db.flush()
    await db.refresh(connector)
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="connector.credentials_updated" if credentials_changed else "connector.updated",
        target_type="connector",
        target_id=str(connector.id),
        metadata={"type": connector.type, "name": connector.name},
    )
    return connector


@router.delete("/connectors/{connector_id}", status_code=204)
async def delete_connector(
    connector_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    connector = await _get_or_404(db, connector_id, user)
    await db.delete(connector)
    try:
        await db.flush()
    except IntegrityError as e:
        # Found live while browser-verifying Phase 8's test console
        # (document/Phases/phase-8-integration-studio-and-forms.md §3d/§4b):
        # every test-send/test-run writes a real ActionRun row
        # (action_runs.connector_id has no cascade, by design — it's an
        # audit trail, not disposable), so a connector that's ever been
        # tested even once previously 500'd here instead of a clean 409 —
        # same pattern as voice_configs.py's delete handler.
        raise HTTPException(
            status_code=409, detail="connector has run history (test sends or live dispatches) and can't be deleted"
        ) from e
    await record_audit_event(
        db,
        tenant_id=uuid.UUID(user.tenant_id),
        actor_type="user",
        actor_id=user.sub,
        action="connector.deleted",
        target_type="connector",
        target_id=str(connector_id),
        metadata={"type": connector.type, "name": connector.name},
    )


@router.post("/connectors/{connector_id}/test", response_model=ActionRunOut)
async def test_connector(
    connector_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> ActionRun:
    connector = await _get_or_404(db, connector_id, user)
    payload = dict(_TEST_PAYLOADS[connector.type])
    if "to" in payload:
        payload["to"] = connector.config.get("test_recipient") or "test@example.com"

    run = await _dispatch(db, connector, payload, trigger="test", call_id=None)
    connector.last_test_at = datetime.now(UTC)
    connector.last_test_ok = run.status == "sent"
    await db.flush()
    await db.refresh(run)
    return run


@router.post("/connectors/{connector_id}/test-run", response_model=ConnectorTestRunOut)
async def test_run_connector(
    connector_id: uuid.UUID,
    body: ConnectorTestRunIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> ConnectorTestRunOut:
    """Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §3d/§4b): the Postman-style test console — pick an operation/saved
    query, supply sample variable values, see the real response. A
    separate endpoint from the pre-existing `POST .../test` (unchanged
    above) rather than an overload of it, so that endpoint's exact old
    contract (no body, canned payload, `ActionRunOut` response) never has
    to change for the connectors that already depend on it."""
    connector = await _get_or_404(db, connector_id, user)
    start = time.monotonic()
    run = await _dispatch(db, connector, body.payload, trigger="test", call_id=None, operation=body.operation)
    latency_ms = (time.monotonic() - start) * 1000
    connector.last_test_at = datetime.now(UTC)
    connector.last_test_ok = run.status == "sent"
    await db.flush()
    return ConnectorTestRunOut(
        ok=run.status == "sent",
        response=run.response_summary,
        error=run.error,
        latency_ms=round(latency_ms, 1),
        action_run_id=run.id,
    )


@router.get("/connectors/{connector_id}/db/schema", response_model=DbSchemaOut)
async def get_connector_db_schema(
    connector_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> DbSchemaOut:
    """Phase 8 §4b: the schema-browser tree — cached in Redis (10 min) so
    clicking between forms while building a query doesn't re-open a DB
    connection every time."""
    connector = await _get_or_404(db, connector_id, user)
    if connector.type != "database":
        raise HTTPException(status_code=422, detail="not a database connector")

    cache_key = f"db_schema:{connector.id}"
    cached = await redis.get(cache_key)
    if cached:
        return DbSchemaOut.model_validate(json.loads(cached))

    credentials = json.loads(decrypt_credentials(connector.credentials_encrypted)) if connector.credentials_encrypted else {}
    try:
        tables = await introspect_schema(connector.config, credentials)
    except Exception as exc:  # noqa: BLE001 - any driver/connection failure surfaces as a clean 502, never a 500
        raise HTTPException(status_code=502, detail=f"couldn't read schema: {exc}") from exc

    result = DbSchemaOut(tables=tables)
    await redis.set(cache_key, result.model_dump_json(), ex=600)
    return result


@router.post("/connectors/curl-import", response_model=CurlImportOut)
async def curl_import(
    body: CurlImportIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
) -> CurlImportOut:
    """Phase 8 §3e: paste a curl command copied straight from an API's own
    docs, get back a ready-to-use operation shape."""
    try:
        parsed = parse_curl(body.command)
    except CurlParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CurlImportOut(**parsed)


@router.get("/action-runs", response_model=list[ActionRunOut])
async def list_action_runs(
    call_id: uuid.UUID | None = None,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[ActionRun]:
    conditions = [ActionRun.tenant_id == uuid.UUID(user.tenant_id)]
    if call_id is not None:
        conditions.append(ActionRun.call_id == call_id)
    result = await db.execute(select(ActionRun).where(*conditions).order_by(desc(ActionRun.created_at)))
    return list(result.scalars().all())


@router.get("/automations", response_model=list[AutomationOut])
async def list_automations(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[Automation]:
    result = await db.execute(select(Automation).where(Automation.tenant_id == uuid.UUID(user.tenant_id)))
    return list(result.scalars().all())


@router.post("/automations", response_model=AutomationOut, status_code=201)
async def create_automation(
    body: AutomationIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Automation:
    await _get_or_404(db, body.connector_id, user)  # 404s if connector isn't this tenant's
    automation = Automation(
        tenant_id=uuid.UUID(user.tenant_id),
        name=body.name,
        trigger_filter=body.trigger_filter,
        connector_id=body.connector_id,
        action_template=body.action_template,
        enabled=body.enabled,
    )
    db.add(automation)
    await db.flush()
    await db.refresh(automation)
    return automation


@router.patch("/automations/{automation_id}", response_model=AutomationOut)
async def update_automation(
    automation_id: uuid.UUID,
    body: AutomationIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> Automation:
    result = await db.execute(
        select(Automation).where(
            Automation.id == automation_id, Automation.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    automation = result.scalar_one_or_none()
    if automation is None:
        raise HTTPException(status_code=404, detail="automation not found")
    await _get_or_404(db, body.connector_id, user)
    automation.name = body.name
    automation.trigger_filter = body.trigger_filter
    automation.connector_id = body.connector_id
    automation.action_template = body.action_template
    automation.enabled = body.enabled
    await db.flush()
    await db.refresh(automation)
    return automation


@router.delete("/automations/{automation_id}", status_code=204)
async def delete_automation(
    automation_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    result = await db.execute(
        select(Automation).where(
            Automation.id == automation_id, Automation.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    automation = result.scalar_one_or_none()
    if automation is None:
        raise HTTPException(status_code=404, detail="automation not found")
    await db.delete(automation)
    await db.flush()


async def _dispatch(
    db: AsyncSession,
    connector: Connector,
    payload: dict,
    *,
    trigger: str,
    call_id: uuid.UUID | None,
    timeout_seconds: float | None = None,
    operation: str | None = None,
) -> ActionRun:
    """`timeout_seconds` (Phase 7,
    document/Phases/phase-7-live-workflow-execution-and-actions.md §4) is
    the live Lookup node's hard ceiling on a tenant-configured API — wrapped
    only around the adapter's own network call, never around the
    surrounding DB writes, so a timeout can't leave a half-executed
    transaction: the `ActionRun` row is always written and always reaches
    a terminal status ("failed", with a timeout message) even when the
    call itself was cut short. `operation` (Phase 8,
    document/Phases/phase-8-integration-studio-and-forms.md §3a) selects
    which of the connector's named operations/saved queries to run —
    `None` means "the connector's own default", identical to every
    pre-Phase-8 caller's behavior."""
    run = ActionRun(
        tenant_id=connector.tenant_id,
        call_id=call_id,
        connector_id=connector.id,
        trigger=trigger,
        status="queued",
        request_summary=payload,
    )
    db.add(run)
    await db.flush()

    credentials: dict = {}
    if connector.credentials_encrypted:
        credentials = json.loads(decrypt_credentials(connector.credentials_encrypted))

    adapter = ADAPTERS[connector.type]
    try:
        if timeout_seconds is not None:
            result = await asyncio.wait_for(
                adapter.send(connector.config, credentials, payload, operation=operation), timeout=timeout_seconds
            )
        else:
            result = await adapter.send(connector.config, credentials, payload, operation=operation)
    except asyncio.TimeoutError:
        run.status = "failed"
        run.response_summary = {}
        run.error = f"timed out after {timeout_seconds}s"
        run.finished_at = datetime.now(UTC)
        await db.flush()
        return run

    run.status = "sent" if result.ok else "failed"
    run.response_summary = result.response_summary
    run.error = result.error
    run.finished_at = datetime.now(UTC)
    await db.flush()
    return run


def _dump(credentials: dict | None) -> str:
    return json.dumps(credentials or {})


async def _get_or_404(db: AsyncSession, connector_id: uuid.UUID, user: auth_lib.TokenClaims) -> Connector:
    result = await db.execute(
        select(Connector).where(Connector.id == connector_id, Connector.tenant_id == uuid.UUID(user.tenant_id))
    )
    connector = result.scalar_one_or_none()
    if connector is None:
        raise HTTPException(status_code=404, detail="connector not found")
    return connector

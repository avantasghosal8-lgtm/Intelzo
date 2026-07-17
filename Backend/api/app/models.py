"""SQLAlchemy 2.0 ORM models — the domain model from
document/Phases/phase-2-multitenant-backend.md §3. RLS policies and DB roles
live in the Alembic migration (they're DDL, not something the ORM layer
expresses), not here.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    embed_allowed_origins: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §4): "per-tenant configurable retention for recordings/transcripts
    # (default 90 d, S3 lifecycle + delete job)". Only recordings are purged
    # by that job today (app/retention.py) — transcripts feed Call
    # Intelligence search and deleting them is a product decision, not just
    # an engineering one, so that half is deliberately not built yet.
    recording_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    # Holidays the AI must not book into (2026-07-17): {"weekly": ["sun", ...],
    # "dates": ["2026-08-15", ...]} — weekly uses the same mon..sun codes as
    # FlowVariable day options; dates are ISO YYYY-MM-DD. Injected into every
    # call's persona as a plain-language notice (see
    # routers/runtime_config.py::build_holiday_notice) rather than threaded
    # through RuntimeConfig as a new field — the agent contract stays
    # unchanged, same pattern as Forms copying into flow variables.
    holidays: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)  # owner|admin|viewer
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VoiceConfig(Base):
    __tablename__ = "voice_configs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    language: Mapped[str] = mapped_column(String, nullable=False)
    stt_provider: Mapped[str] = mapped_column(String, nullable=False)
    stt_params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    tts_provider: Mapped[str] = mapped_column(String, nullable=False)
    tts_params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    llm_provider: Mapped[str] = mapped_column(String, nullable=False)
    llm_params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CallFlow(Base):
    __tablename__ = "call_flows"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft")  # draft|published|archived
    flow_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Phase 3.2 (document/Phases/phase-3.2-flow-studio.md §5): identifies a
    # version *lineage* — "New draft" clones keep the same flow_group_id and
    # bump `version`. Publishing only archives/repoints within this group,
    # not tenant-wide, so multiple independent flows can be published at
    # once. Every pre-3.2 row's flow_group_id was backfilled to the first
    # row sharing its (tenant_id, name) — see the flow_group_id migration.
    flow_group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6):
    # a prompt-type flow may name a Form as its post-call structured-
    # extraction schema — `app/call_analysis.py` reads this to decide
    # whether to run the extraction LLM task alongside the existing
    # summary/sentiment analysis. Nullable/unused by workflow-type flows,
    # which already capture in-call (Phase 7).
    extraction_form_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("forms.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TelephonyEndpoint(Base):
    __tablename__ = "telephony_endpoints"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String, nullable=False)  # pstn_did|web_embed|sip_uri
    address: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    voice_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("voice_configs.id"), nullable=False
    )
    call_flow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_flows.id"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String, nullable=False, default="both")
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    endpoint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("telephony_endpoints.id"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String, nullable=False)
    livekit_room: Mapped[str | None] = mapped_column(String, nullable=True)
    caller_id: Mapped[str | None] = mapped_column(String, nullable=True)
    callee_id: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="ringing")
    outcome: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    recording_s3_key: Mapped[str | None] = mapped_column(String, nullable=True)


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id"), nullable=False)
    seq: Mapped[int] = mapped_column(nullable=False)
    speaker: Mapped[str] = mapped_column(String, nullable=False)  # user|agent
    text: Mapped[str] = mapped_column(String, nullable=False)
    language: Mapped[str | None] = mapped_column(String, nullable=True)
    started_ms: Mapped[int | None] = mapped_column(nullable=True)
    ended_ms: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # See CallFlow.flow_group_id's Computed() column docstring — same
    # GENERATED ALWAYS ... STORED pattern, so the ORM never writes to it.
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True), nullable=True
    )


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        UniqueConstraint(
            "call_id", "provider", "metric", "occurred_at", name="uq_usage_events_idempotency"
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UsageMetricsMonthly(Base):
    __tablename__ = "usage_metrics_monthly"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), primary_key=True
    )
    month: Mapped[str] = mapped_column(String, primary_key=True)  # "2026-07"
    calls_count: Mapped[int] = mapped_column(default=0)
    call_minutes: Mapped[float] = mapped_column(Numeric, default=0)
    stt_seconds: Mapped[float] = mapped_column(Numeric, default=0)
    tts_characters: Mapped[float] = mapped_column(Numeric, default=0)
    llm_tokens: Mapped[float] = mapped_column(Numeric, default=0)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String, nullable=False)
    price_inr_month: Mapped[float] = mapped_column(Numeric, nullable=False)
    included_call_minutes: Mapped[int] = mapped_column(nullable=False)
    included_tts_chars: Mapped[int] = mapped_column(nullable=False)
    included_stt_seconds: Mapped[int] = mapped_column(nullable=False)
    overage_policy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3a):
    # "retire" a plan tier without breaking every tenant/subscription row
    # still FK'd to it — a retired plan just stops showing up as an option
    # to assign to a (new) tenant, existing assignments are untouched.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DidPool(Base):
    """Phase 4 (document/Phases/phase-4-telephony-and-sip.md §3): platform-
    owned inventory of Plivo phone numbers. Not tenant-scoped — same "shared
    catalog, no RLS" shape as `Plan` — a number only becomes tenant data once
    assigned (at which point the tenant creates a `TelephonyEndpoint` row
    pointing at it, same as any other endpoint). `cooling_off_until` lets a
    released number go back to `available` automatically on read (no cron
    job needed) once the cooling-off window passes."""

    __tablename__ = "did_pool"

    number: Mapped[str] = mapped_column(String, primary_key=True)  # E.164
    provider: Mapped[str] = mapped_column(String, nullable=False, default="plivo")
    monthly_cost_inr: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="available")  # available|assigned|cooling_off
    assigned_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cooling_off_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    key_hash: Mapped[str] = mapped_column(String, nullable=False)
    # Last 4 chars of the *plaintext* key, captured once at creation — a
    # hash's tail reveals nothing about the actual key, so this can't be
    # derived after the fact, only stored up front. Not a secret on its own.
    key_preview: Mapped[str] = mapped_column(String, nullable=False, default="")
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class KbCollection(Base):
    """Phase 3.3 (document/Phases/phase-3.3-knowledge-base.md): a named group
    of documents a flow's Knowledge node (or a tenant-wide prompt-flow tool)
    searches within."""

    __tablename__ = "kb_collections"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KbDocument(Base):
    """One uploaded file. Only its *extracted text* is persisted (as
    `KbChunk` rows) — the original bytes aren't kept, so there's no
    re-processing/download-original feature this phase (see status note)."""

    __tablename__ = "kb_documents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    collection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kb_collections.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    mime: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="processing")  # processing|ready|failed
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class KbChunk(Base):
    """A retrieval unit. `tsv` is a Postgres `GENERATED ALWAYS ... STORED`
    column (see the migration) — deliberately not mapped with a Python-side
    default/value here, so the ORM never includes it in an INSERT/UPDATE
    column list (which Postgres would reject for a generated column)."""

    __tablename__ = "kb_chunks"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kb_documents.id"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(String, nullable=False)
    # `Computed(...)` tells SQLAlchemy this column is database-computed, so
    # it's excluded from INSERT/UPDATE statements entirely — Postgres
    # rejects any write that even mentions a `GENERATED ALWAYS ... STORED`
    # column (see the migration's raw-SQL DDL for the actual expression;
    # this Python-side copy only affects statement compilation, not schema
    # generation, since the column already exists from the migration).
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True), nullable=True
    )


class Connector(Base):
    """Phase 3.4 (document/Phases/phase-3.4-connectors-and-actions.md): a
    tenant-configured integration (email/SMS/WhatsApp/webhook). Credentials
    are Fernet-encrypted at rest and never round-tripped in API responses —
    only `credentials_preview` (e.g. masked last-4) is ever shown, same
    pattern as `ApiKey.key_preview`."""

    __tablename__ = "connectors"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String, nullable=False)  # email_smtp|sms|whatsapp|webhook
    name: Mapped[str] = mapped_column(String, nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    credentials_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    credentials_preview: Mapped[str] = mapped_column(String, nullable=False, default="")
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ActionRun(Base):
    """One dispatch attempt through a connector — in-call action node,
    post-call automation, or a manual "send test" from Settings."""

    __tablename__ = "action_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id"), nullable=True, index=True
    )
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id"), nullable=False)
    trigger: Mapped[str] = mapped_column(String, nullable=False)  # in_call|automation|test
    status: Mapped[str] = mapped_column(String, nullable=False, default="queued")  # queued|sent|failed
    request_summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    response_summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Automation(Base):
    """Post-call rule: `WHEN call ends AND trigger_filter matches THEN send
    action_template through connector_id`. v1 is one action per automation —
    see the phase-3.4 doc's status note for why."""

    __tablename__ = "automations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    trigger_filter: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id"), nullable=False)
    action_template: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CallAnalysis(Base):
    """Phase 3.5 (document/Phases/phase-3.5-call-intelligence.md): one
    LLM-composed analysis per call. `goal_achieved` is null unless the
    call's flow declared a `success_criteria` (workflow-type flows only)."""

    __tablename__ = "call_analyses"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    call_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id"), nullable=False, unique=True
    )
    summary: Mapped[str] = mapped_column(String, nullable=False)
    sentiment: Mapped[str] = mapped_column(String, nullable=False)  # positive|neutral|negative
    goal_achieved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    goal_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    model: Mapped[str] = mapped_column(String, nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Form(Base):
    """Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5a):
    a standalone, reusable typed field list a tenant builds once on the
    Forms page and attaches to any flow. `fields` is a JSON list of
    `intelzo_schemas.FlowVariable`-shaped dicts, validated against that
    exact model at the API layer (`app/routers/forms.py`) — the single
    source of truth for what a "field" is stays the schema package every
    other part of this codebase already uses, not a second definition.
    Deliberately NOT referenced by `RuntimeConfig`/the engine: attaching a
    form to a flow copies its `fields` into the flow's own `variables` at
    attach time (portal-side), so the agent never needs a "form" concept —
    see the phase doc's status note for the full rationale."""

    __tablename__ = "forms"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String, nullable=False, default="")
    fields: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CallCapture(Base):
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §6c): the "voice-filled intake form" submission — one row per call, the
    exact values a workflow-type call's variables ended up with, reported on
    the same call-end request that already exists (no new endpoint).
    `call_flow_id` pins the exact published flow *version* this was
    captured against — load-bearing, not decorative: a `TelephonyEndpoint`
    repoints to a new published version over time, so "which field
    definitions was this captured against" is not derivable later, only
    recorded at write time (same form-version pattern any multi-tenant
    custom-fields product uses — see the phase doc's industry survey).

    Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6/§7)
    adds `form_id`/`source`: `source` distinguishes the pre-existing
    in-call capture path (`"in_call"`, the default — every pre-Phase-8 row
    backfills here) from the new post-call LLM extraction path
    (`"post_call"`) for prompt-type flows. `form_id` is only ever set for
    `"post_call"` rows, where it's unambiguous (the flow's own
    `extraction_form_id`); an in-call capture's flow `variables` may or may
    not trace back to an attached form (forms are copied in at attach
    time, not referenced live), so it's left NULL rather than guessed."""

    __tablename__ = "call_captures"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    call_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id"), nullable=False, unique=True
    )
    call_flow_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("call_flows.id"), nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    form_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("forms.id"), nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False, default="in_call")  # in_call|post_call
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlatformAdmin(Base):
    """Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3a): a
    platform operator, not a tenant. Deliberately *not* in
    TENANT_SCOPED_TABLES/no RLS policy — there's no tenant_id to key a
    policy on, and no DB role other than the owner role can even see this
    table (see the migration's grants). The cross-tenant admin identity is
    enforced entirely at the auth layer (auth.require_platform_admin), the
    same way a normal user's tenant isolation is enforced at the DB layer —
    two different mechanisms for two structurally different kinds of actor."""

    __tablename__ = "platform_admins"

    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Subscription(Base):
    """Phase 5 §3a: the auditable record `billing.assign_plan()` produces —
    one row per plan assignment, old ones marked `superseded` rather than
    deleted, so "which plan was this tenant on in month X" stays answerable.
    `source` is what makes a manual admin click and a future payment-gateway
    webhook the same code path with a different label, not two designs."""

    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id"), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")  # active|superseded|canceled
    source: Mapped[str] = mapped_column(String, nullable=False)  # manual|razorpay_webhook
    actor: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Invoice(Base):
    """Phase 5 §6 task 6: one draft/issued/paid invoice per tenant per
    month, generated from `usage_metrics_monthly` + the plan's price +
    computed overage. Manual invoicing this phase (§5) — no payment
    gateway writes `paid_at` yet, that's a finance/ops action."""

    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("tenant_id", "month", name="uq_invoices_tenant_month"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    month: Mapped[str] = mapped_column(String, nullable=False)  # "2026-07"
    plan_amount_inr: Mapped[float] = mapped_column(Numeric, nullable=False)
    overage_amount_inr: Mapped[float] = mapped_column(Numeric, nullable=False, default=0)
    line_items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft")  # draft|issued|paid
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    """Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    §4): append-only record of who changed what. `tenant_id` is the tenant
    the action concerns (set even for platform-admin actions like plan
    assignment, so a tenant owner can see "plan changed by platform admin on
    <date>" in their own log) — nullable only for a hypothetical
    tenant-less platform action nothing here currently produces.
    `metadata_` holds structured fields for a "who did what" review (ids,
    emails, old/new values) — never call/transcript content or unencrypted
    credentials (see app/audit.py). Append-only is enforced at the DB-grant level (see the migration:
    app_user/service_user get SELECT+INSERT only, no UPDATE/DELETE), not
    just by convention."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True, index=True
    )
    actor_type: Mapped[str] = mapped_column(String, nullable=False)  # user|platform_admin|service
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False, index=True)  # e.g. "connector.credentials_updated"
    target_type: Mapped[str] = mapped_column(String, nullable=False)
    target_id: Mapped[str] = mapped_column(String, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UsageAlert(Base):
    """Phase 5 §6 task 7: one row per (tenant, month, metric, threshold)
    notification actually sent — the dedupe key that stops a tenant hovering
    around 80% from getting the same alert on every call."""

    __tablename__ = "usage_alerts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "month", "metric", "threshold_pct", name="uq_usage_alerts_dedupe"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    month: Mapped[str] = mapped_column(String, nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    threshold_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Tables with tenant_id — used to generate RLS policies uniformly in the
# migration and to parameterize the cross-tenant-isolation test.
TENANT_SCOPED_TABLES = [
    "users",
    "voice_configs",
    "call_flows",
    "telephony_endpoints",
    "calls",
    "transcripts",
    "usage_events",
    "usage_metrics_monthly",
    "api_keys",
    "kb_collections",
    "kb_documents",
    "kb_chunks",
    "connectors",
    "action_runs",
    "automations",
    "call_analyses",
    "subscriptions",
    "invoices",
    "usage_alerts",
    "audit_log",
    "call_captures",
]

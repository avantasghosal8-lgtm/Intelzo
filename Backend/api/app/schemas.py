"""Pydantic request/response models for the tenant-facing and internal APIs
(document/Phases/phase-2-multitenant-backend.md §4). Distinct from
intelzo_schemas.RuntimeConfig, which is the agent-facing contract produced
by the /runtime-config resolver, not a generic CRUD shape.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from intelzo_schemas import FlowVariable


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MeResponse(BaseModel):
    user_id: str
    tenant_id: str
    role: str
    email: str
    tenant_name: str


class VoiceConfigIn(BaseModel):
    name: str
    language: str
    stt_provider: str
    stt_params: dict[str, Any] = {}
    tts_provider: str
    tts_params: dict[str, Any] = {}
    llm_provider: str
    llm_params: dict[str, Any] = {}
    is_default: bool = False


class VoiceConfigOut(VoiceConfigIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CallFlowIn(BaseModel):
    name: str
    flow_json: dict[str, Any]
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6):
    # a prompt-type flow's post-call structured-extraction schema. `None`
    # (the default, same as `name`/`flow_json` here) means "no extraction
    # form" — always a full replace, not a partial-update sentinel, same
    # semantics as this schema's other two fields.
    extraction_form_id: uuid.UUID | None = None


class CallFlowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    version: int
    status: str
    flow_json: dict[str, Any]
    flow_group_id: uuid.UUID
    extraction_form_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class FlowValidateIn(BaseModel):
    flow_json: dict[str, Any]


class FlowValidationIssueOut(BaseModel):
    code: str
    message: str
    node_id: str | None = None


class FlowValidateOut(BaseModel):
    valid: bool
    issues: list[FlowValidationIssueOut]


class FlowSimulateIn(BaseModel):
    session_id: str | None = None
    message: str | None = None


class FlowSimulateOut(BaseModel):
    session_id: str
    reply: str
    current_node: str
    variables: dict[str, Any]
    done: bool
    trace: list[str]


class TelephonyEndpointIn(BaseModel):
    kind: str
    # Optional: web_embed addresses are auto-generated server-side when
    # omitted (document/Phases/phase-3-portal-and-embed.md §2's
    # emb_a1b2c3 format) — pstn_did/sip_uri still require a real address.
    address: str | None = None
    voice_config_id: uuid.UUID
    call_flow_id: uuid.UUID
    direction: str = "both"


class TelephonyEndpointOut(TelephonyEndpointIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    address: str  # always populated once persisted — narrows Base's optional-for-input field
    status: str
    created_at: datetime


class InternalCallStart(BaseModel):
    tenant_id: uuid.UUID
    endpoint_id: uuid.UUID
    direction: str
    livekit_room: str | None = None
    caller_id: str | None = None
    callee_id: str | None = None


class InternalCallUpdate(BaseModel):
    tenant_id: uuid.UUID
    answered_at: datetime | None = None
    ended_at: datetime | None = None
    status: str | None = None
    outcome: dict[str, Any] | None = None
    recording_s3_key: str | None = None
    # Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    # §6c): the "voice-filled intake form" values a workflow-type call's
    # EngineState.variables ended up with, reported on the same call-end
    # request rather than a new endpoint. call_flow_id pins the exact
    # published flow version these were captured against — required
    # whenever captured_variables is present, since "which form was this"
    # isn't derivable later (see the call_captures model docstring).
    captured_variables: dict[str, Any] | None = None
    call_flow_id: uuid.UUID | None = None


class TranscriptItem(BaseModel):
    seq: int
    speaker: str
    text: str
    language: str | None = None
    started_ms: int | None = None
    ended_ms: int | None = None


class TranscriptBatch(BaseModel):
    tenant_id: uuid.UUID
    items: list[TranscriptItem]


class UsageEventIn(BaseModel):
    tenant_id: uuid.UUID
    call_id: uuid.UUID
    provider: str
    metric: str
    quantity: float
    occurred_at: datetime


class UsageEventBatch(BaseModel):
    tenant_id: uuid.UUID
    events: list[UsageEventIn]


# --- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md)
# — the agent's in-call tool seams: knowledge search, real-time API lookup,
# and fire-and-forget action dispatch, all service-token authed like every
# other /internal/* route. ---


class InternalKbSearchIn(BaseModel):
    tenant_id: uuid.UUID
    collections: list[uuid.UUID] = Field(default_factory=list)
    query: str
    top_k: int = 5


class InternalKbSearchOut(BaseModel):
    snippets: list[str]


class InternalLookupIn(BaseModel):
    tenant_id: uuid.UUID
    connector_id: uuid.UUID
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3a):
    # which named operation/saved query to run. Defaults to "default",
    # matching `LookupNode.operation`'s own default — every pre-Phase-8
    # caller (which never set this) resolves identically.
    operation: str = "default"
    request: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = 3.0
    call_id: uuid.UUID | None = None


class InternalLookupOut(BaseModel):
    ok: bool
    response: dict[str, Any]
    error: str | None = None


class InternalActionDispatchIn(BaseModel):
    tenant_id: uuid.UUID
    connector_id: uuid.UUID
    payload: dict[str, Any] = Field(default_factory=dict)
    call_id: uuid.UUID | None = None


# --- Phase 3 (document/Phases/phase-3-portal-and-embed.md) — portal-facing
# read/management schemas. Distinct from the internal (agent-facing) schemas
# above: these back GET-heavy, JWT-authenticated routes rather than the
# agent's write-only /internal/* ingestion endpoints. ---


class CallListItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    endpoint_id: uuid.UUID
    direction: str
    caller_id: str | None
    callee_id: str | None
    started_at: datetime
    answered_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None
    status: str
    # Phase 3.5: left-joined from call_analyses, None until analyzed.
    sentiment: str | None = None
    goal_achieved: bool | None = None


class PaginatedCalls(BaseModel):
    items: list[CallListItemOut]
    total: int
    page: int
    page_size: int


class CallOut(CallListItemOut):
    outcome: dict[str, Any] | None
    has_recording: bool


class CallCaptureOut(BaseModel):
    """Phase 7 §6c/§6d: the call detail page's "Captured details" card —
    `data` alongside the pinned flow version's own variable definitions
    (name/type/label/options), so the portal can render labels and option
    text rather than raw variable names."""

    model_config = ConfigDict(from_attributes=True)
    call_id: uuid.UUID
    call_flow_id: uuid.UUID
    data: dict[str, Any]
    variable_defs: list[dict[str, Any]]
    created_at: datetime


class TranscriptItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    seq: int
    speaker: str
    text: str
    language: str | None
    started_ms: int | None
    ended_ms: int | None


class RecordingUrlOut(BaseModel):
    url: str


class VoiceCatalogEntry(BaseModel):
    id: str
    label: str
    language: str | None = None
    gender: str | None = None
    preview_url: str | None = None


class UsageDailyPoint(BaseModel):
    date: str  # "YYYY-MM-DD"
    calls_count: int
    call_minutes: float
    stt_seconds: float
    tts_characters: float
    llm_tokens: float


class UsageDailyOut(BaseModel):
    from_date: str
    to_date: str
    points: list[UsageDailyPoint]


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    price_inr_month: float
    included_call_minutes: int
    included_tts_chars: int
    included_stt_seconds: int


class UsageSummaryOut(BaseModel):
    calls_today: int
    calls_count_mtd: int
    call_minutes_mtd: float
    stt_seconds_mtd: float
    tts_characters_mtd: float
    llm_tokens_mtd: float
    success_rate_pct: float | None
    plan: PlanOut | None
    plan_minutes_usage_pct: float | None


_WEEKDAY_CODES = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


class TenantHolidays(BaseModel):
    """Days the AI receptionist must not book into: recurring weekly
    closures (mon..sun codes, matching flow day options) plus specific ISO
    dates (festivals, one-off closures)."""

    model_config = ConfigDict(extra="forbid")
    weekly: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)

    @field_validator("weekly")
    @classmethod
    def _valid_weekdays(cls, v: list[str]) -> list[str]:
        bad = [d for d in v if d not in _WEEKDAY_CODES]
        if bad:
            raise ValueError(f"unknown weekday code(s): {bad} — use mon..sun")
        return v

    @field_validator("dates")
    @classmethod
    def _valid_dates(cls, v: list[str]) -> list[str]:
        for d in v:
            try:
                date.fromisoformat(d)
            except ValueError as exc:
                raise ValueError(f"'{d}' is not a valid YYYY-MM-DD date") from exc
        return v


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    status: str
    embed_allowed_origins: list[str]
    holidays: TenantHolidays = Field(default_factory=TenantHolidays)
    created_at: datetime


class TenantUpdateIn(BaseModel):
    name: str | None = None
    embed_allowed_origins: list[str] | None = None
    holidays: TenantHolidays | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    role: str
    last_login_at: datetime | None
    created_at: datetime


class UserCreateIn(BaseModel):
    email: str
    password: str
    role: str = "viewer"


class UserUpdateIn(BaseModel):
    role: str | None = None
    password: str | None = None


class ApiKeyOut(BaseModel):
    id: uuid.UUID
    name: str
    scopes: list[str]
    key_preview: str
    created_at: datetime
    revoked_at: datetime | None


class ApiKeyCreateIn(BaseModel):
    name: str
    scopes: list[str] = []


class ApiKeyCreatedOut(ApiKeyOut):
    key: str


class TelephonyEndpointUpdateIn(BaseModel):
    voice_config_id: uuid.UUID | None = None
    call_flow_id: uuid.UUID | None = None
    direction: str | None = None
    status: str | None = None


class EmbedTokenRequest(BaseModel):
    embed_key: str


class EmbedTokenResponse(BaseModel):
    livekit_url: str
    token: str
    room: str


class KbCollectionIn(BaseModel):
    name: str
    is_default: bool = False


class KbCollectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    is_default: bool
    created_at: datetime
    document_count: int = 0


class KbDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    collection_id: uuid.UUID
    title: str
    mime: str
    size_bytes: int
    status: str
    error: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KbSearchIn(BaseModel):
    query: str
    collection_ids: list[uuid.UUID] | None = None
    top_k: int = 5


class KbSearchResultOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    text: str
    rank: float


class KbSearchOut(BaseModel):
    results: list[KbSearchResultOut]


class KbAskIn(BaseModel):
    query: str
    collection_ids: list[uuid.UUID] | None = None


class KbAskOut(BaseModel):
    answer: str | None
    answer_available: bool
    sources: list[KbSearchResultOut]


class ConnectorIn(BaseModel):
    type: str  # webhook|email_smtp|sms|whatsapp|api_lookup|database
    name: str
    config: dict[str, Any] = Field(default_factory=dict)
    # Write-only — never returned. None on update means "leave unchanged".
    credentials: dict[str, Any] | None = None


class ConnectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    type: str
    name: str
    config: dict[str, Any]
    credentials_preview: str
    status: str
    last_test_at: datetime | None
    last_test_ok: bool | None
    created_at: datetime
    updated_at: datetime


class ActionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    call_id: uuid.UUID | None
    connector_id: uuid.UUID
    trigger: str
    status: str
    request_summary: dict[str, Any]
    response_summary: dict[str, Any] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ConnectorTestRunIn(BaseModel):
    """Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §3d/§4b): the test console's request — a sample set of variable
    values/bind params plus which named operation/query to exercise.
    Distinct from the pre-existing `POST /connectors/{id}/test` (which
    keeps its exact old canned-payload contract for webhook/email/sms/
    whatsapp) so nothing about that endpoint's response shape changes."""

    operation: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ConnectorTestRunOut(BaseModel):
    ok: bool
    response: dict[str, Any] | None
    error: str | None
    latency_ms: float
    action_run_id: uuid.UUID


class DbColumnOut(BaseModel):
    name: str
    data_type: str


class DbTableOut(BaseModel):
    name: str
    schema_name: str
    columns: list[DbColumnOut]


class DbSchemaOut(BaseModel):
    tables: list[DbTableOut]


class CurlImportIn(BaseModel):
    command: str


class CurlImportOut(BaseModel):
    method: str
    url: str
    headers: dict[str, str]
    body_mode: str
    body: dict[str, Any] = Field(default_factory=dict)
    body_raw: str | None = None


class FormIn(BaseModel):
    """Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
    §5a): `fields` reuses `intelzo_schemas.FlowVariable` directly rather
    than a second field-shape definition — the exact same date/time/email/
    phone types, validation knobs (`confirm`/`min`/`max`/`pattern`/
    `allow_past`/`allow_future`), and select/multiselect options a flow's
    own `variables` list already understands."""

    name: str
    description: str = ""
    fields: list[FlowVariable] = Field(default_factory=list)


class FormOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str
    fields: list[FlowVariable]
    created_at: datetime
    updated_at: datetime


class AutomationIn(BaseModel):
    name: str
    trigger_filter: dict[str, Any] = Field(default_factory=dict)
    connector_id: uuid.UUID
    action_template: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class AutomationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    trigger_filter: dict[str, Any]
    connector_id: uuid.UUID
    action_template: dict[str, Any]
    enabled: bool
    created_at: datetime


class CallAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    call_id: uuid.UUID
    summary: str
    sentiment: str
    goal_achieved: bool | None
    goal_reason: str | None
    tags: list[str]
    model: str
    prompt_version: int
    created_at: datetime


# --- Phase 4 (document/Phases/phase-4-telephony-and-sip.md) ---


class DidPoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    number: str
    provider: str
    monthly_cost_inr: float | None
    status: str
    assigned_tenant_id: uuid.UUID | None
    assigned_at: datetime | None
    cooling_off_until: datetime | None
    created_at: datetime


class OutboundCallIn(BaseModel):
    endpoint_id: uuid.UUID
    to_number: str
    context: dict[str, Any] = Field(default_factory=dict)


class OutboundCallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    endpoint_id: uuid.UUID
    direction: str
    caller_id: str | None
    callee_id: str | None
    status: str
    started_at: datetime
    answered_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None


# --- Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md) — plans,
# platform-admin auth, subscriptions, invoices, margin. ---


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class AdminMeResponse(BaseModel):
    admin_id: str
    email: str


class PlanCatalogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    price_inr_month: float
    included_call_minutes: int
    included_tts_chars: int
    included_stt_seconds: int
    overage_policy: dict[str, Any]
    is_active: bool


class PlanCatalogIn(BaseModel):
    name: str
    price_inr_month: float
    included_call_minutes: int
    included_tts_chars: int
    included_stt_seconds: int
    overage_policy: dict[str, Any] = Field(default_factory=dict)


class PlanCatalogUpdateIn(BaseModel):
    name: str | None = None
    price_inr_month: float | None = None
    included_call_minutes: int | None = None
    included_tts_chars: int | None = None
    included_stt_seconds: int | None = None
    overage_policy: dict[str, Any] | None = None
    is_active: bool | None = None


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    plan_id: uuid.UUID
    period_start: datetime
    period_end: datetime
    status: str
    source: str
    actor: str | None
    created_at: datetime


class AdminTenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    status: str
    plan_id: uuid.UUID | None
    plan_name: str | None = None
    created_at: datetime


class AssignPlanIn(BaseModel):
    plan_id: uuid.UUID


class MarginRowOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    plan_name: str | None
    revenue_inr: float
    stt_cost_inr: float
    tts_cost_inr: float
    infra_allocation_inr: float
    vendor_cost_inr: float
    total_cost_inr: float
    gross_margin_inr: float
    gross_margin_pct: float | None


class MarginReportOut(BaseModel):
    month: str
    rows: list[MarginRowOut]


class PlanUsageOut(BaseModel):
    plan: PlanOut | None
    subscription_status: str | None
    month: str
    call_minutes_used: float
    call_minutes_pct: float | None
    stt_seconds_used: float
    stt_seconds_pct: float | None
    tts_characters_used: float
    tts_characters_pct: float | None
    projected_call_minutes_month_end: float | None
    soft_limit_pct: int
    hard_limit_pct: int
    over_soft_limit: bool
    over_hard_limit: bool


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    month: str
    plan_amount_inr: float
    overage_amount_inr: float
    line_items: list[Any]
    status: str
    issued_at: datetime | None
    paid_at: datetime | None
    created_at: datetime


class InvoiceStatusUpdateIn(BaseModel):
    status: Literal["issued", "paid"]


class UsageAlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    month: str
    metric: str
    threshold_pct: int
    notified_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID | None
    actor_type: str
    actor_id: str
    action: str
    target_type: str
    target_id: str
    metadata_: dict[str, Any] = Field(serialization_alias="metadata")
    created_at: datetime

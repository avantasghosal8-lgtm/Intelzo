// Hand-written mirror of Backend/api/app/schemas.py — kept minimal to what
// the portal actually renders. Source of truth is the FastAPI backend; if
// these drift, the backend's OpenAPI schema at /docs is the tiebreaker.

export type Role = "owner" | "admin" | "viewer";

export interface MeResponse {
  user_id: string;
  tenant_id: string;
  role: Role;
  email: string;
  tenant_name: string;
}

export interface VoiceConfig {
  id: string;
  tenant_id: string;
  name: string;
  language: string;
  stt_provider: string;
  stt_params: Record<string, unknown>;
  tts_provider: string;
  tts_params: Record<string, unknown>;
  llm_provider: string;
  llm_params: Record<string, unknown>;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export type VoiceConfigInput = Omit<
  VoiceConfig,
  "id" | "tenant_id" | "created_at" | "updated_at"
>;

export interface PromptFlowJson {
  type: "prompt";
  system_prompt: string;
  greeting: string;
  tools?: { name: string; url: string; schema?: string }[];
  handoff?: { number: string; reasons: string[] };
}

export interface FlowPosition {
  x: number;
  y: number;
}

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5b)
// added date/time/datetime/email/phone — additive to the original five.
export type FlowVariableType =
  | "string"
  | "number"
  | "boolean"
  | "select"
  | "multiselect"
  | "date"
  | "time"
  | "datetime"
  | "email"
  | "phone";

export interface FlowVariable {
  name: string;
  type: FlowVariableType;
  label: string;
  description: string;
  required: boolean;
  options: string[];
  // Phase 8 §5b validation knobs — all optional/defaulted server-side, so
  // every pre-Phase-8 variable object still round-trips fine without them.
  confirm?: boolean;
  min?: number | null;
  max?: number | null;
  pattern?: string;
  allow_past?: boolean;
  allow_future?: boolean;
}

export interface StartNode {
  id: string;
  kind: "start";
  greeting: string;
  position: FlowPosition;
}

export interface ConversationNode {
  id: string;
  kind: "conversation";
  objective: string;
  collect: string[];
  position: FlowPosition;
}

export type DecisionWhen = "default" | { intent: string } | { var: string; eq: unknown };

export interface DecisionBranch {
  when: DecisionWhen;
  to: string;
}

export interface DecisionNode {
  id: string;
  kind: "decision";
  branches: DecisionBranch[];
  position: FlowPosition;
}

export interface KnowledgeNode {
  id: string;
  kind: "knowledge";
  collections: string[];
  fallback: string;
  position: FlowPosition;
}

export interface ActionNode {
  id: string;
  kind: "action";
  action: Record<string, unknown>;
  to: string;
  position: FlowPosition;
}

export interface LookupNode {
  id: string;
  kind: "lookup";
  connector_id: string;
  // Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3a):
  // which named operation (API) or saved query (database) to run.
  // Optional — omitted/undefined means the connector's own "default".
  operation?: string;
  request_template: Record<string, unknown>;
  response_mapping: Record<string, string>;
  to: string;
  on_error: string;
  timeout_seconds: number;
  position: FlowPosition;
}

export interface TransferNode {
  id: string;
  kind: "transfer";
  number: string;
  to: string;
  position: FlowPosition;
}

export interface EndNode {
  id: string;
  kind: "end";
  closing: string;
  outcome_tag: string;
  position: FlowPosition;
}

export type FlowNode =
  | StartNode
  | ConversationNode
  | DecisionNode
  | KnowledgeNode
  | ActionNode
  | LookupNode
  | TransferNode
  | EndNode;

export interface FlowEdge {
  from: string;
  to: string;
}

export interface WorkflowSettings {
  persona_prompt: string;
  max_duration_seconds: number;
  success_criteria: string;
}

export interface WorkflowFlowJson {
  type: "workflow";
  settings: WorkflowSettings;
  variables: FlowVariable[];
  nodes: FlowNode[];
  edges: FlowEdge[];
}

export type FlowJson = PromptFlowJson | WorkflowFlowJson;

export interface CallFlow {
  id: string;
  tenant_id: string;
  name: string;
  version: number;
  status: "draft" | "published" | "archived";
  flow_json: FlowJson;
  flow_group_id: string;
  // Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §6):
  // a prompt-type flow's post-call structured-extraction schema.
  extraction_form_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface FlowValidationIssue {
  code: string;
  message: string;
  node_id: string | null;
}

export interface FlowValidateResult {
  valid: boolean;
  issues: FlowValidationIssue[];
}

export interface FlowSimulateResult {
  session_id: string;
  reply: string;
  current_node: string;
  variables: Record<string, unknown>;
  done: boolean;
  trace: string[];
}

export interface TelephonyEndpoint {
  id: string;
  tenant_id: string;
  kind: "pstn_did" | "web_embed" | "sip_uri";
  address: string;
  voice_config_id: string;
  call_flow_id: string;
  direction: "inbound" | "outbound" | "both";
  status: string;
  created_at: string;
}

export interface CallListItem {
  id: string;
  endpoint_id: string;
  direction: string;
  caller_id: string | null;
  callee_id: string | null;
  started_at: string;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  status: string;
  sentiment: Sentiment | null;
  goal_achieved: boolean | null;
}

export interface Call extends CallListItem {
  outcome: Record<string, unknown> | null;
  has_recording: boolean;
}

export interface PaginatedCalls {
  items: CallListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface TranscriptItem {
  seq: number;
  speaker: string;
  text: string;
  language: string | null;
  started_ms: number | null;
  ended_ms: number | null;
}

export interface VoiceCatalogEntry {
  id: string;
  label: string;
  language: string | null;
  gender: string | null;
  preview_url: string | null;
}

export interface UsageDailyPoint {
  date: string;
  calls_count: number;
  call_minutes: number;
  stt_seconds: number;
  tts_characters: number;
  llm_tokens: number;
}

export interface UsageDaily {
  from_date: string;
  to_date: string;
  points: UsageDailyPoint[];
}

export interface Plan {
  id: string;
  name: string;
  price_inr_month: number;
  included_call_minutes: number;
  included_tts_chars: number;
  included_stt_seconds: number;
}

export interface UsageSummary {
  calls_today: number;
  calls_count_mtd: number;
  call_minutes_mtd: number;
  stt_seconds_mtd: number;
  tts_characters_mtd: number;
  llm_tokens_mtd: number;
  success_rate_pct: number | null;
  plan: Plan | null;
  plan_minutes_usage_pct: number | null;
}

export interface TenantHolidays {
  weekly: string[];
  dates: string[];
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  status: string;
  embed_allowed_origins: string[];
  holidays: TenantHolidays;
  created_at: string;
}

export interface User {
  id: string;
  email: string;
  role: Role;
  last_login_at: string | null;
  created_at: string;
}

export interface ApiKey {
  id: string;
  name: string;
  scopes: string[];
  key_preview: string;
  created_at: string;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKey {
  key: string;
}

export interface ApiErrorBody {
  detail?: string;
}

export interface KbCollection {
  id: string;
  tenant_id: string;
  name: string;
  is_default: boolean;
  created_at: string;
  document_count: number;
}

export interface KbDocument {
  id: string;
  tenant_id: string;
  collection_id: string;
  title: string;
  mime: string;
  size_bytes: number;
  status: "processing" | "ready" | "failed";
  error: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KbSearchResult {
  chunk_id: string;
  document_id: string;
  document_title: string;
  text: string;
  rank: number;
}

export interface KbAskResult {
  answer: string | null;
  answer_available: boolean;
  sources: KbSearchResult[];
}

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §4)
// added "database" — additive to the original five.
export type ConnectorType = "webhook" | "email_smtp" | "sms" | "whatsapp" | "api_lookup" | "database";

export interface Connector {
  id: string;
  tenant_id: string;
  type: ConnectorType;
  name: string;
  config: Record<string, unknown>;
  credentials_preview: string;
  status: string;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  created_at: string;
  updated_at: string;
}

// Phase 8 §3a: one named request shape inside an api_lookup connector's
// `config.operations` array.
export interface ApiOperation {
  name: string;
  method: string;
  url?: string;
  path?: string;
  headers?: Record<string, string>;
  query?: { key: string; value: string }[];
  body_mode?: "none" | "json" | "form" | "raw";
  body?: Record<string, unknown>;
  body_raw?: string;
  timeout_seconds?: number;
  retry?: { attempts?: number; backoff_seconds?: number };
}

// Phase 8 §4a: one saved, named, bind-parameterized query inside a
// database connector's `config.queries` array.
export interface DbQuery {
  name: string;
  sql: string;
  params: string[];
  is_write?: boolean;
}

export interface ConnectorTestRunResult {
  ok: boolean;
  response: Record<string, unknown> | null;
  error: string | null;
  latency_ms: number;
  action_run_id: string;
}

export interface DbColumn {
  name: string;
  data_type: string;
}

export interface DbTable {
  name: string;
  schema_name: string;
  columns: DbColumn[];
}

export interface DbSchema {
  tables: DbTable[];
}

export interface CurlImportResult {
  method: string;
  url: string;
  headers: Record<string, string>;
  body_mode: "none" | "json" | "raw";
  body: Record<string, unknown>;
  body_raw: string | null;
}

export interface Form {
  id: string;
  tenant_id: string;
  name: string;
  description: string;
  fields: FlowVariable[];
  created_at: string;
  updated_at: string;
}

export interface AuditLogEntry {
  id: string;
  tenant_id: string | null;
  actor_type: "user" | "platform_admin" | "service";
  actor_id: string;
  action: string;
  target_type: string;
  target_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ActionRun {
  id: string;
  tenant_id: string;
  call_id: string | null;
  connector_id: string;
  trigger: "in_call" | "automation" | "test";
  status: "queued" | "sent" | "failed";
  request_summary: Record<string, unknown>;
  response_summary: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Automation {
  id: string;
  tenant_id: string;
  name: string;
  trigger_filter: Record<string, unknown>;
  connector_id: string;
  action_template: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
}

export type Sentiment = "positive" | "neutral" | "negative";

export interface CallAnalysis {
  id: string;
  tenant_id: string;
  call_id: string;
  summary: string;
  sentiment: Sentiment;
  goal_achieved: boolean | null;
  goal_reason: string | null;
  tags: string[];
  model: string;
  prompt_version: number;
  created_at: string;
}

export type DidPoolStatus = "available" | "assigned" | "cooling_off";

export interface DidPoolNumber {
  number: string;
  provider: string;
  monthly_cost_inr: number | null;
  status: DidPoolStatus;
  assigned_tenant_id: string | null;
  assigned_at: string | null;
  cooling_off_until: string | null;
  created_at: string;
}

export interface OutboundCall {
  id: string;
  tenant_id: string;
  endpoint_id: string;
  direction: string;
  caller_id: string | null;
  callee_id: string | null;
  status: string;
  started_at: string;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
}

// --- Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md) ---

export interface PlanCatalogEntry {
  id: string;
  name: string;
  price_inr_month: number;
  included_call_minutes: number;
  included_tts_chars: number;
  included_stt_seconds: number;
  overage_policy: { soft_pct?: number; hard_pct?: number; overage_rates?: { call_minute_inr?: number } };
  is_active: boolean;
}

export type PlanCatalogInput = Omit<PlanCatalogEntry, "id" | "is_active">;

export interface Subscription {
  id: string;
  tenant_id: string;
  plan_id: string;
  period_start: string;
  period_end: string;
  status: "active" | "superseded" | "canceled";
  source: "manual" | "razorpay_webhook";
  actor: string | null;
  created_at: string;
}

export interface AdminTenant {
  id: string;
  name: string;
  slug: string;
  status: string;
  plan_id: string | null;
  plan_name: string | null;
  created_at: string;
}

export interface MarginRow {
  tenant_id: string;
  tenant_name: string;
  plan_name: string | null;
  revenue_inr: number;
  stt_cost_inr: number;
  tts_cost_inr: number;
  infra_allocation_inr: number;
  vendor_cost_inr: number;
  total_cost_inr: number;
  gross_margin_inr: number;
  gross_margin_pct: number | null;
}

export interface MarginReport {
  month: string;
  rows: MarginRow[];
}

export interface Invoice {
  id: string;
  tenant_id: string;
  month: string;
  plan_amount_inr: number;
  overage_amount_inr: number;
  line_items: { description: string; amount_inr: number }[];
  status: "draft" | "issued" | "paid";
  issued_at: string | null;
  paid_at: string | null;
  created_at: string;
}

// --- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) ---

export interface CallCapture {
  call_id: string;
  call_flow_id: string;
  data: Record<string, unknown>;
  variable_defs: FlowVariable[];
  created_at: string;
}

export interface PlanUsage {
  plan: Plan | null;
  subscription_status: string | null;
  month: string;
  call_minutes_used: number;
  call_minutes_pct: number | null;
  stt_seconds_used: number;
  stt_seconds_pct: number | null;
  tts_characters_used: number;
  tts_characters_pct: number | null;
  projected_call_minutes_month_end: number | null;
  soft_limit_pct: number;
  hard_limit_pct: number;
  over_soft_limit: boolean;
  over_hard_limit: boolean;
}

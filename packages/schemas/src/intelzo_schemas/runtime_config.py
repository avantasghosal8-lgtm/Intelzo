"""The RuntimeConfig contract: Backend/api's GET /runtime-config response
shape (Phase 2+), consumed by AI/agent to build the STT/LLM/TTS pipeline.

`ProviderConfig.params` is intentionally provider-shaped, not a
lowest-common-denominator schema — its keys map ~1:1 onto the chosen
provider's SDK constructor kwargs (see AI/providers/pipeline.py). `language`
and `provider` selection live at the top level because they're shared across
STT/TTS, not duplicated inside each provider's params.

`FlowConfig` is a discriminated union on `type`: `PromptFlowConfig` (the
original v1 shape — one static system prompt + greeting) and
`WorkflowFlowConfig` (Phase 3.2 "Flow Studio" — explicit conversation
steps/branches/variables). Both live in this shared package rather than
`packages/flow-engine` so every consumer (Backend/api, AI/agent,
AI/providers) sees one contract; `packages/flow-engine` imports these types
and adds the *behavior* (validator + executor) on top.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    params: dict[str, Any] = Field(default_factory=dict)


class PromptFlowConfig(BaseModel):
    """The v1 flow shape — one static system prompt + greeting, no steps.
    Every flow created before Phase 3.2 parses as this variant, byte-
    identical to the original (pre-union) `FlowConfig`."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["prompt"] = "prompt"
    system_prompt: str
    greeting: str


# --- Workflow flow shape (Phase 3.2 "Flow Studio") -------------------------


class NodePosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = 0
    y: float = 0


class FlowVariable(BaseModel):
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §6a): the "voice-filled intake form" field definition. `select`/
    `multiselect` are additive to the original three scalar types — every
    pre-Phase-7 flow's variables parse unchanged (new fields default,
    `type` only ever adds new literal values). `options` is meaningful only
    for the two choice types; the validator enforces that split
    (non-empty for select/multiselect, absent otherwise) rather than the
    schema, so a flow author gets a clear validation message instead of a
    silent Pydantic error.

    Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5b)
    adds `date`/`time`/`datetime`/`email`/`phone` — again additive literals,
    every pre-Phase-8 flow parses unchanged. `confirm`/`min`/`max`/`pattern`/
    `allow_past`/`allow_future` are the validation knobs those five (plus
    `number`/`string`) use; all default to "no extra constraint" so an
    existing variable definition's behavior is untouched until an author
    opts in. Phase 8 deliberately does *not* add a separate "Form" type to
    this shared contract — a portal-authored Form's fields are copied into
    a flow's own `variables` list at attach time (see the phase doc's
    status note for why), so the agent/engine only ever need to understand
    `FlowVariable`, never a second "form" concept."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: Literal[
        "string", "number", "boolean", "select", "multiselect", "date", "time", "datetime", "email", "phone"
    ] = "string"
    label: str = ""
    description: str = ""
    required: bool = False
    options: list[str] = Field(default_factory=list)
    # Phase 8 §5b: read the collected value back to the caller and require
    # an explicit yes before accepting it — the voice-UX answer to
    # typo-prone fields (phone/email) an LLM transcribed from audio.
    confirm: bool = False
    min: float | None = None
    max: float | None = None
    pattern: str = ""
    allow_past: bool = True
    allow_future: bool = True


class StartNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["start"] = "start"
    greeting: str
    position: NodePosition = Field(default_factory=NodePosition)


class ConversationNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["conversation"] = "conversation"
    objective: str
    collect: list[str] = Field(default_factory=list)
    position: NodePosition = Field(default_factory=NodePosition)


class DecisionBranch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Either {"intent": "..."} (LLM-classified), {"var": "...", "eq": <value>}
    # (evaluated in code against collected variables — never by the LLM), or
    # the literal "default" — the one branch every decision node must have,
    # taken when nothing else matches. See intelzo_flow_engine.engine for how
    # these are actually evaluated ("LLM inside guardrails": rules decide in
    # code; the LLM is only consulted for intent branches, and only when no
    # rule branch already matched).
    when: dict[str, Any] | Literal["default"]
    to: str


class DecisionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["decision"] = "decision"
    branches: list[DecisionBranch]
    position: NodePosition = Field(default_factory=NodePosition)


class KnowledgeNode(BaseModel):
    """Stub node kind — activated by Phase 3.3's knowledge base. Until then
    the engine always takes `fallback` and records a trace note that this
    step is a stub, rather than pretending to search anything."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["knowledge"] = "knowledge"
    collections: list[str] = Field(default_factory=list)
    fallback: str
    position: NodePosition = Field(default_factory=NodePosition)


class ActionNode(BaseModel):
    """Stub node kind — activated by Phase 3.4's connectors. Until then the
    engine no-ops and follows `to` directly."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["action"] = "action"
    action: dict[str, Any] = Field(default_factory=dict)
    to: str
    position: NodePosition = Field(default_factory=NodePosition)


class LookupNode(BaseModel):
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §4): a real-time, synchronous request/response call to a tenant's own
    system mid-conversation — "do you have a room for 2 on August 20th?"
    hitting a real PMS API, not an LLM guess. `request_template` is
    {{var}}-rendered from collected flow variables via the engine's
    existing `render_template`; `response_mapping` maps response field
    names to flow variable names the engine writes back. `on_error` is
    required, not optional — a flow author cannot publish a Lookup node
    without an explicit fallback for a slow/failing third-party API (see
    the phase doc's latency-risk section)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["lookup"] = "lookup"
    connector_id: str
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3a):
    # which of the connector's named operations (API) or saved queries (DB)
    # to run. Defaults to "default" — every pre-Phase-8 connector has
    # exactly one implicit operation named "default" (see
    # `connector_adapters._normalize_operations`), so existing Lookup nodes
    # keep working unchanged.
    operation: str = "default"
    request_template: dict[str, Any] = Field(default_factory=dict)
    # Phase 8 §3c: values may be dot/bracket paths ("data.rooms[0].price"),
    # not just flat top-level keys — resolved by the engine's
    # `_resolve_response_path`. A bare key is just a single-segment path, so
    # every pre-Phase-8 flat mapping still works unchanged.
    response_mapping: dict[str, str] = Field(default_factory=dict)
    to: str
    on_error: str
    timeout_seconds: float = 3.0
    position: NodePosition = Field(default_factory=NodePosition)


class TransferNode(BaseModel):
    """Disabled until Phase 4 (telephony) ships live call transfer — the
    engine treats this as a stub that announces the transfer, then follows
    `to` (there is no real PSTN handoff to perform yet)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["transfer"] = "transfer"
    number: str
    to: str
    position: NodePosition = Field(default_factory=NodePosition)


class EndNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["end"] = "end"
    closing: str
    outcome_tag: str = "completed"
    position: NodePosition = Field(default_factory=NodePosition)


WorkflowNode = Annotated[
    Union[
        StartNode,
        ConversationNode,
        DecisionNode,
        KnowledgeNode,
        ActionNode,
        LookupNode,
        TransferNode,
        EndNode,
    ],
    Field(discriminator="kind"),
]


class FlowEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Aliased because `from` is a Python keyword; wire format (and the plan
    # doc's examples) use plain "from"/"to" keys.
    from_: str = Field(alias="from")
    to: str


class WorkflowSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona_prompt: str
    max_duration_seconds: int = 600
    # Consumed by Phase 3.5's goal-scoring, not by the engine itself — carried
    # here now so flows authored in 3.2 don't need a later migration.
    success_criteria: str = ""
    # Ambient knowledge grounding (2026-07-17): KB collection ids searched on
    # *every* conversation turn with the caller's own words, so questions
    # asked mid-intake ("who are the coaches?") get grounded answers without
    # routing through a dedicated Knowledge node. Empty (the default, and
    # every pre-existing flow) = no per-turn search, byte-identical behavior.
    knowledge_collections: list[str] = Field(default_factory=list)


class WorkflowFlowConfig(BaseModel):
    """Step-based flow (Phase 3.2 "Flow Studio"): explicit conversation
    nodes, rule/LLM-routed branching, variables collected mid-call. See
    document/Phases/phase-3.2-flow-studio.md §2 for the full node-kind
    catalog and the rationale for keeping `PromptFlowConfig` alongside it
    rather than replacing it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["workflow"] = "workflow"
    settings: WorkflowSettings
    variables: list[FlowVariable] = Field(default_factory=list)
    nodes: list[WorkflowNode]
    edges: list[FlowEdge]

    def node(self, node_id: str) -> WorkflowNode | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def start_node(self) -> StartNode:
        for n in self.nodes:
            if isinstance(n, StartNode):
                return n
        raise ValueError("workflow flow has no start node")


FlowConfig = Annotated[Union[PromptFlowConfig, WorkflowFlowConfig], Field(discriminator="type")]


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    endpoint_id: str
    # Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md):
    # workflow-type flows template {{tenant_name}} into greetings/personas
    # (e.g. "Hi, thanks for calling {{tenant_name}}!"). Backend/api's text
    # simulator has always had this for free (direct DB access); a live call
    # only ever sees this resolved contract, so it has to travel here.
    # Defaults to "" — every pre-Phase-7 producer of a RuntimeConfig (the
    # demo fixture, older cached entries) parses unchanged.
    tenant_name: str = ""
    # The resolved `call_flows.id` this config's `flow` came from — needed
    # to report captured intake-form values back pinned to the exact
    # version they were collected against (§6c). Defaults to "" for the
    # same backward-compatibility reason as `tenant_name`.
    call_flow_id: str = ""
    language: str
    stt: ProviderConfig
    llm: ProviderConfig
    tts: ProviderConfig
    flow: FlowConfig

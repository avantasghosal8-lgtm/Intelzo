"""Turn-based executor for `WorkflowFlowConfig` — the shared engine behind
Backend/api's `POST /call-flows/{id}/simulate` (text) and, since Phase 7
(document/Phases/phase-7-live-workflow-execution-and-actions.md), AI/agent's
live voice session too. `KnowledgeSearcher`/`LookupExecutor`/
`ActionDispatcher` are the three seams that make Knowledge/Lookup/Action
nodes do something real instead of a stub — every seam is optional
(`None` by default), so a caller that hasn't wired one (older tests, the
original text simulator before Phase 7) keeps the pre-Phase-7 stub/dry-run
behavior unchanged.

Design: "LLM inside guardrails." Rule branches (`{"var": ..., "eq": ...}`)
are evaluated in plain Python against collected variables — never by the
LLM. The LLM is only consulted for three narrow things: (1) open-ended
conversation replies + variable extraction inside a `conversation` node,
(2) intent classification for a `decision` node's LLM-routed branches when
no rule branch already matched, and (3) a short opening line when a
`conversation` node is entered. This keeps transitions deterministic and
auditable (see `StepResult.trace`) instead of trusting the model to decide
control flow.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

import phonenumbers

from intelzo_schemas import (
    ActionNode,
    ConversationNode,
    DecisionNode,
    EndNode,
    FlowVariable,
    KnowledgeNode,
    LookupNode,
    StartNode,
    TransferNode,
    WorkflowFlowConfig,
)

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_CHOICE_VARIABLE_TYPES = {"select", "multiselect"}
# Reserved variable name a Knowledge node writes grounding text into — not a
# flow-author-declared variable, consumed by the next conversation node's
# system prompt (see Engine._system_with_knowledge). Leading underscore
# marks it as engine-internal, same convention `_knowledge_found` uses for
# the escape hatch a Decision node can branch on.
_KNOWLEDGE_CONTEXT_VAR = "_knowledge_context"
_KNOWLEDGE_FOUND_VAR = "_knowledge_found"

# Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3c): a
# response-mapping key is a dot/bracket path ("data.rooms[0].price"), not
# just a flat top-level key. A bare key is a single-segment path, so every
# pre-Phase-8 flat mapping resolves identically through this same walker.
_PATH_SEGMENT_RE = re.compile(r"([^.\[\]]+)|\[(\d+)\]")

_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")
_DATETIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ]([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")

_YES_WORDS = {"yes", "yeah", "yep", "yup", "correct", "right", "confirm", "confirmed", "sure", "ok", "okay", "true"}
_NO_WORDS = {"no", "nope", "wrong", "incorrect", "nah", "false"}

# Script ranges → the language name used in the mirror-language directive
# (_caller_language_directive). A static persona rule ("reply in the
# caller's language") proved too weak live — models kept replying in
# English to native-script Tamil (observed 2026-07-13); an explicit
# per-turn directive derived from the caller's last message is deterministic.
_SCRIPT_LANGUAGES = (
    ((0x0B80, 0x0BFF), "Tamil"),
    ((0x0900, 0x097F), "Hindi"),
)


def _caller_language_directive(state: EngineState) -> str:
    """An explicit reply-language instruction for the established
    conversation language — a majority vote over the last few caller turns,
    not just the newest one. Telephone STT intermittently renders an
    utterance in an entirely wrong script (Tamil speech transcribed as
    Gurmukhi/Malayalam/Odia, observed live 2026-07-13, which flipped the
    agent into Punjabi mid-booking); unsupported scripts get no vote, so a
    single garbage transcription can't flip the language, while a genuine
    switch (consistent new-script turns, or a clearly Latin/English
    message) still takes effect."""
    recent_user = [m.get("content", "") for m in state.history if m.get("role") == "user"][-4:]
    if not recent_user:
        return ""
    # A substantial, clearly-Latin newest message means the caller switched
    # (back) to English — drop the directive and let the persona's default
    # language rules apply. Short Latin fillers ("ok") don't count.
    newest = recent_user[-1]
    if len(newest) >= 12 and all(ord(ch) < 0x0900 for ch in newest):
        return ""
    counts: dict[str, int] = {}
    raw_counts: dict[str, int] = {}
    message_hits: dict[str, int] = {}
    for weight, content in ((2 if i == len(recent_user) - 1 else 1, c) for i, c in enumerate(recent_user)):
        seen_in_message: set[str] = set()
        for ch in content:
            cp = ord(ch)
            for (lo, hi), language in _SCRIPT_LANGUAGES:
                if lo <= cp <= hi:
                    counts[language] = counts.get(language, 0) + weight
                    raw_counts[language] = raw_counts.get(language, 0) + 1
                    seen_in_message.add(language)
                    break
        for language in seen_in_message:
            message_hits[language] = message_hits.get(language, 0) + 1
    if not counts:
        return ""
    language = max(counts, key=lambda k: counts[k])
    # Evidence threshold (on raw, unweighted counts): direct a language only
    # if it appears in 2+ recent caller turns, or one substantial turn (a
    # real sentence, ≥15 script chars). A lone short blip in a script —
    # e.g. Marathi-tagged "बरोबर आहे" mid-English-call (live 2026-07-17) —
    # must not flip the reply language; with no directive the persona's
    # stickiness rules govern.
    if message_hits.get(language, 0) < 2 and raw_counts.get(language, 0) < 15:
        return ""
    return (
        f"\n\nIMPORTANT: this conversation is in {language}. Write the reply in "
        f"{language}, in {language} script — even if the caller's latest message "
        "was transcribed in some other script (telephone transcription noise). "
        "Widely used English words (chess, class, booking, timing) may stay in "
        "English inside the sentence, matching natural spoken code-mixing."
    )


def _resolve_response_path(response: dict[str, Any], path: str) -> tuple[bool, Any]:
    """Walks a dot/bracket path through a lookup response. Returns
    `(found, value)` rather than a sentinel — `None` is a legitimate value a
    tenant's own API might actually return for a field."""
    current: Any = response
    for key, index in _PATH_SEGMENT_RE.findall(path):
        if key:
            if not isinstance(current, dict) or key not in current:
                return False, None
            current = current[key]
        else:
            idx = int(index)
            if not isinstance(current, list) or not (0 <= idx < len(current)):
                return False, None
            current = current[idx]
    return True, current


def validate_typed_value(var: FlowVariable | None, value: Any) -> Any:
    """Code-side validation/normalization of an (LLM-)extracted value
    against a `FlowVariable`'s declared type — never trust the model to
    have followed the type contract. Returns `None` for anything invalid
    (the caller decides what "invalid" means for its own control flow —
    the engine's live turn loop re-asks; Backend/api's post-call
    extraction, Phase 8 §6, just leaves that field out of the capture).
    Module-level (not an `Engine` method) so both the live in-call
    collection loop and post-call structured extraction validate against
    exactly one implementation, never two copies drifting apart."""
    if value is None:
        return None
    if var is None:
        return value
    if var.type == "select":
        return next((o for o in var.options if str(value).strip().lower() == o.lower()), None)
    if var.type == "multiselect":
        if not isinstance(value, list):
            return None
        matched = [o for o in var.options if any(str(v).strip().lower() == o.lower() for v in value)]
        return matched or None
    if var.type == "number":
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        if var.min is not None and num < var.min:
            return None
        if var.max is not None and num > var.max:
            return None
        return num
    if var.type == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("true", "yes", "y"):
                return True
            if lowered in ("false", "no", "n"):
                return False
        return None
    if var.type == "date":
        return _validate_date(value, var)
    if var.type == "time":
        return _validate_time(value)
    if var.type == "datetime":
        return _validate_datetime(value, var)
    if var.type == "email":
        return _validate_email(value)
    if var.type == "phone":
        return _validate_phone(value)
    if var.type == "string" and var.pattern:
        text = str(value)
        try:
            matched = re.fullmatch(var.pattern, text)
        except re.error:
            return None
        return text if matched else None
    return value


def _validate_date(value: Any, var: FlowVariable) -> Any:
    try:
        parsed = date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None
    today = datetime.now().date()
    if not var.allow_past and parsed < today:
        return None
    if not var.allow_future and parsed > today:
        return None
    return parsed.isoformat()


def _validate_time(value: Any) -> Any:
    match = _TIME_RE.match(str(value).strip())
    if not match:
        return None
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def _validate_datetime(value: Any, var: FlowVariable) -> Any:
    match = _DATETIME_RE.match(str(value).strip())
    if not match:
        return None
    try:
        parsed_date = date.fromisoformat(match.group(1))
    except ValueError:
        return None
    combined = datetime(
        parsed_date.year, parsed_date.month, parsed_date.day, int(match.group(2)), int(match.group(3))
    )
    now = datetime.now()
    if not var.allow_past and combined < now:
        return None
    if not var.allow_future and combined > now:
        return None
    return combined.strftime("%Y-%m-%dT%H:%M")


def _validate_email(value: Any) -> Any:
    text = str(value).strip().lower()
    return text if _EMAIL_RE.fullmatch(text) else None


def _validate_phone(value: Any) -> Any:
    try:
        parsed = phonenumbers.parse(str(value).strip(), "IN")
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def collect_field_hint(name: str, var: FlowVariable | None) -> str:
    """The JSON-shape hint for one field in an LLM extraction prompt —
    shared (Phase 8 §6) between the engine's live in-call collection turn
    and Backend/api's post-call structured extraction, so both ask the
    model for the same normalized shape per type."""
    if var is None:
        return f'"{name}": <value or null>'
    if var.type == "select":
        return f'"{name}": <exactly one of {var.options}, or null>'
    if var.type == "multiselect":
        return f'"{name}": <a JSON array with any subset of {var.options}, or null>'
    if var.type == "number":
        return f'"{name}": <a number, or null>'
    if var.type == "boolean":
        return f'"{name}": <true, false, or null>'
    if var.type == "date":
        return f'"{name}": <ISO date YYYY-MM-DD resolved against today\'s date, or null>'
    if var.type == "time":
        return f'"{name}": <24-hour time HH:MM, or null>'
    if var.type == "datetime":
        return f'"{name}": <ISO datetime YYYY-MM-DDTHH:MM resolved against today\'s date, or null>'
    if var.type == "email":
        return f'"{name}": <email address exactly as spelled out, or null>'
    if var.type == "phone":
        return f'"{name}": <phone number as digits, or null>'
    return f'"{name}": <value or null>'


class LLMClient(Protocol):
    """Minimal async chat-completion seam — `intelzo_flow_engine.testing.FakeLLM`
    implements this for deterministic tests; Backend/api's simulate endpoint
    implements it as a thin wrapper over `livekit-plugins-sarvam`'s LLM."""

    async def complete(self, *, system: str, messages: list[dict[str, str]]) -> str: ...


class KnowledgeSearcher(Protocol):
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §3) seam — search a tenant's knowledge base for real. Returns ranked
    snippet texts already filtered to the node's `collections`; an empty
    list means "nothing found," which the engine treats identically to a
    raised exception (both fold through to the same "no grounding
    available" path) — an implementation doesn't need to distinguish the
    two for the engine's sake."""

    async def search(self, *, collections: list[str], query: str) -> list[str]: ...


class LookupExecutor(Protocol):
    """Phase 7 §4 seam — a real-time request/response call to a tenant's
    own system (e.g. "is a room free on this date"). Implementations should
    raise on timeout/failure rather than return a sentinel — the engine
    catches broadly at this specific boundary and takes the node's
    `on_error`, by design (see the phase doc's latency-risk section: a
    slow/failing third-party API must never hang a live call)."""

    async def call(
        self, *, connector_id: str, operation: str, request: dict[str, Any], timeout_seconds: float
    ) -> dict[str, Any]: ...


class ActionDispatcher(Protocol):
    """Phase 7 §5 seam — fire-and-forget dispatch through a tenant's
    connector during a live call (SMS/WhatsApp/email — including a
    `calendar_invite` — or webhook). Deliberately asymmetric with
    `LookupExecutor`: an Action node always continues to `to` regardless of
    outcome, matching post-call automations' existing fire-and-forget
    semantics — a dispatch failure is recorded for operator visibility on
    the implementation's own side (an `ActionRun` row), never blocks the
    conversation."""

    async def dispatch(self, *, connector_id: str, payload: dict[str, Any]) -> None: ...


def render_template(
    text: str, variables: dict[str, Any], *, tenant_name: str = "", caller_number: str = ""
) -> str:
    builtins = {"tenant_name": tenant_name, "caller_number": caller_number}

    def _sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key in variables and variables[key] is not None:
            value = variables[key]
            # multiselect values are lists — "{{preferred_days}}" should read
            # "sat, sun", not Python's own list repr.
            if isinstance(value, list):
                return ", ".join(str(v) for v in value)
            return str(value)
        if key in builtins:
            return str(builtins[key])
        return m.group(0)

    return _TEMPLATE_RE.sub(_sub, text)


@dataclass
class EngineState:
    current_node: str
    variables: dict[str, Any] = field(default_factory=dict)
    history: list[dict[str, str]] = field(default_factory=list)
    done: bool = False
    outcome_tag: str | None = None
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5b):
    # the "read it back and ask" loop for `confirm: true` variables.
    # `pending_confirmation` names the field whose value was just read back
    # and is awaiting a yes/no; `confirmed` accumulates field names that
    # have passed confirmation once (never re-asked afterward, even if the
    # value is re-extracted verbatim on a later turn). Both default to
    # "nothing pending" so every pre-Phase-8 session round-trips unchanged.
    pending_confirmation: str | None = None
    confirmed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_node": self.current_node,
            "variables": self.variables,
            "history": self.history,
            "done": self.done,
            "outcome_tag": self.outcome_tag,
            "pending_confirmation": self.pending_confirmation,
            "confirmed": self.confirmed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EngineState:
        return cls(
            current_node=data["current_node"],
            variables=dict(data.get("variables", {})),
            history=list(data.get("history", [])),
            done=bool(data.get("done", False)),
            outcome_tag=data.get("outcome_tag"),
            pending_confirmation=data.get("pending_confirmation"),
            confirmed=list(data.get("confirmed", [])),
        )


@dataclass
class StepResult:
    reply: str
    state: EngineState
    trace: list[str]


class Engine:
    """One instance per flow definition. State is passed in/out explicitly
    rather than held on the instance, so a single `Engine` can serve many
    concurrent sessions — Backend/api round-trips `EngineState` through
    Redis between HTTP turns."""

    def __init__(
        self,
        flow: WorkflowFlowConfig,
        llm: LLMClient,
        *,
        tenant_name: str = "",
        knowledge_searcher: KnowledgeSearcher | None = None,
        lookup_executor: LookupExecutor | None = None,
        action_dispatcher: ActionDispatcher | None = None,
    ):
        self.flow = flow
        self.llm = llm
        self.tenant_name = tenant_name
        self.knowledge_searcher = knowledge_searcher
        self.lookup_executor = lookup_executor
        self.action_dispatcher = action_dispatcher
        self._variable_defs: dict[str, FlowVariable] = {v.name: v for v in flow.variables}

    async def start(self) -> StepResult:
        start_node = self.flow.start_node()
        state = EngineState(current_node=start_node.id)
        trace = [f"start:{start_node.id}"]
        greeting = render_template(start_node.greeting, state.variables, tenant_name=self.tenant_name)
        state.history.append({"role": "assistant", "content": greeting})

        next_id = self._single_outgoing(start_node.id)
        advance_reply, state = await self._advance(next_id, state, trace)
        reply = f"{greeting}\n\n{advance_reply}" if advance_reply else greeting
        return StepResult(reply=reply, state=state, trace=trace)

    async def step(self, state: EngineState, user_message: str) -> StepResult:
        if state.done:
            raise ValueError("this simulation has already ended")
        trace: list[str] = []
        state.history.append({"role": "user", "content": user_message})

        node = self.flow.node(state.current_node)
        if not isinstance(node, ConversationNode):
            # Only conversation nodes wait for user input — reaching here
            # means the flow is parked somewhere the validator should have
            # caught (e.g. a decision node with no auto-advance target).
            raise ValueError(f"session is parked at non-conversation node '{state.current_node}'")

        trace.append(f"conversation:{node.id}")

        # Phase 8 §5b: this turn's message answers a confirmation question
        # asked at the end of the *previous* turn, not the node's own
        # collection objective — resolve it first, then decide whether
        # anything still needs asking before falling through to a normal
        # extraction turn.
        just_resolved: str | None = None
        if state.pending_confirmation is not None:
            just_resolved = state.pending_confirmation
            await self._resolve_confirmation(just_resolved, user_message, state, trace)
            if node.collect and self._is_collected_all(node.collect, state):
                # Confirming just satisfied everything this node needed —
                # advance without running another LLM extraction turn on a
                # message that was only ever a yes/no answer.
                next_id = self._single_outgoing(node.id)
                advance_reply, state = await self._advance(next_id, state, trace)
                return StepResult(reply=advance_reply, state=state, trace=trace)

        reply_text, extracted = await self._llm_turn(node, state)
        for k, v in extracted.items():
            if k == just_resolved:
                continue  # already resolved above this turn — don't let a stray re-extraction override it
            validated = self._validate_extracted(k, v)
            if validated is not None:
                state.variables[k] = validated
        state.history.append({"role": "assistant", "content": reply_text})

        needs_confirmation = self._next_confirmation_needed(node.collect, state, exclude=just_resolved)
        if needs_confirmation is not None:
            state.pending_confirmation = needs_confirmation
            question = self._confirmation_question(needs_confirmation, state)
            state.history.append({"role": "assistant", "content": question})
            reply = f"{reply_text}\n\n{question}"
            return StepResult(reply=reply, state=state, trace=trace)

        if not self._is_collected_all(node.collect, state):
            return StepResult(reply=reply_text, state=state, trace=trace)

        next_id = self._single_outgoing(node.id)
        advance_reply, state = await self._advance(next_id, state, trace)
        reply = f"{reply_text}\n\n{advance_reply}" if advance_reply else reply_text
        return StepResult(reply=reply, state=state, trace=trace)

    # -- internals -----------------------------------------------------

    def _render_action_payload(self, action: dict[str, Any], state: EngineState) -> dict[str, Any]:
        def _render(obj: Any) -> Any:
            if isinstance(obj, str):
                return render_template(obj, state.variables, tenant_name=self.tenant_name)
            if isinstance(obj, dict):
                return {k: _render(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_render(v) for v in obj]
            return obj

        return _render(action)

    def _single_outgoing(self, node_id: str) -> str:
        targets = [e.to for e in self.flow.edges if e.from_ == node_id]
        if len(targets) != 1:
            raise ValueError(f"node '{node_id}' must have exactly one outgoing edge, found {len(targets)}")
        return targets[0]

    async def _advance(self, node_id: str, state: EngineState, trace: list[str]) -> tuple[str, EngineState]:
        """Cascades through non-interactive nodes (decision/knowledge/action/
        transfer) until landing on a `conversation` node (produces its
        opening line and waits) or an `end` node (produces its closing and
        terminates). Every user-visible segment along the way (a transfer
        stub's announcement, the final opening/closing line) is collected
        and joined — not just the last one — so a transfer-then-end chain
        doesn't silently swallow the transfer announcement."""
        visited: set[str] = set()
        spoken: list[str] = []
        while True:
            if node_id in visited:
                raise ValueError(f"cycle detected while auto-advancing through '{node_id}'")
            visited.add(node_id)
            node = self.flow.node(node_id)
            if node is None:
                raise ValueError(f"flow references missing node '{node_id}'")

            if isinstance(node, DecisionNode):
                trace.append(f"decision:{node.id}")
                node_id = await self._evaluate_decision(node, state)
                continue

            if isinstance(node, KnowledgeNode):
                node_id = await self._run_knowledge_node(node, state, trace)
                continue

            if isinstance(node, LookupNode):
                node_id = await self._run_lookup_node(node, state, trace)
                continue

            if isinstance(node, ActionNode):
                rendered = self._render_action_payload(node.action, state)
                if self.action_dispatcher is None:
                    # Dry-run only: render the templated payload so the trace
                    # shows exactly what *would* be sent, but never dispatch
                    # it — the original Phase 3.2 stub behavior, kept as the
                    # default for any caller (the text simulator, old tests)
                    # that hasn't wired a dispatcher.
                    trace.append(f"action:{node.id} (dry-run) payload={rendered}")
                else:
                    # Phase 7 §5: real dispatch, fire-and-forget — the node
                    # always continues to `to` regardless of outcome (see
                    # `ActionDispatcher`'s docstring); a dispatch failure is
                    # visible on the implementation's own side (an
                    # `ActionRun` row), never blocks this conversation.
                    connector_id = str(rendered.get("connector_id", ""))
                    try:
                        await self.action_dispatcher.dispatch(connector_id=connector_id, payload=rendered)
                        trace.append(f"action:{node.id} dispatched payload={rendered}")
                    except Exception as exc:  # noqa: BLE001 - fire-and-forget: never blocks the flow
                        trace.append(f"action:{node.id} dispatch failed ({exc}) — continuing anyway")
                node_id = node.to
                continue

            if isinstance(node, TransferNode):
                trace.append(f"transfer:{node.id} (stub — telephony not live yet)")
                state.current_node = node.id
                reply = f"I'll transfer you to {node.number} now."
                state.history.append({"role": "assistant", "content": reply})
                spoken.append(reply)
                node_id = node.to
                continue

            if isinstance(node, ConversationNode):
                trace.append(f"conversation:{node.id} (opening)")
                state.current_node = node.id
                # An opening line is decoration on top of whatever was
                # already spoken (greeting/previous node) — a transient LLM
                # failure here must degrade to skipping it, never propagate:
                # live, an exception at this point crashes the agent job
                # into dead air before the caller hears anything (observed
                # 2026-07-12). The next caller utterance drives a normal
                # `step()`, which has its own repair path.
                try:
                    opening = await self._llm_opening(node, state)
                except Exception:
                    trace.append(f"conversation:{node.id} (opening failed — skipped)")
                    opening = ""
                if opening:
                    state.history.append({"role": "assistant", "content": opening})
                    spoken.append(opening)
                return "\n\n".join(spoken), state

            if isinstance(node, EndNode):
                trace.append(f"end:{node.id}")
                state.current_node = node.id
                state.done = True
                state.outcome_tag = node.outcome_tag
                closing = render_template(node.closing, state.variables, tenant_name=self.tenant_name)
                state.history.append({"role": "assistant", "content": closing})
                spoken.append(closing)
                return "\n\n".join(spoken), state

            raise ValueError(f"unhandled node kind for '{node_id}'")  # pragma: no cover

    async def _evaluate_decision(self, node: DecisionNode, state: EngineState) -> str:
        rule_branches = [b for b in node.branches if isinstance(b.when, dict) and "var" in b.when]
        intent_branches = [b for b in node.branches if isinstance(b.when, dict) and "intent" in b.when]
        default_branch = next(b for b in node.branches if b.when == "default")

        for b in rule_branches:
            assert isinstance(b.when, dict)
            if state.variables.get(b.when["var"]) == b.when.get("eq"):
                return b.to

        if intent_branches:
            intents = [b.when["intent"] for b in intent_branches if isinstance(b.when, dict)]
            classified = await self.llm.complete(
                system=(
                    "Classify the user's most recent message into exactly one of these "
                    f"intents: {', '.join(intents)}. If none apply, reply with the single "
                    "word 'none'. Reply with only the intent word, nothing else."
                ),
                messages=state.history[-6:],
            )
            classified = classified.strip().lower()
            for b in intent_branches:
                assert isinstance(b.when, dict)
                if str(b.when["intent"]).lower() == classified:
                    return b.to

        return default_branch.to

    async def _run_knowledge_node(self, node: KnowledgeNode, state: EngineState, trace: list[str]) -> str:
        """Phase 7 §3: real search when `self.knowledge_searcher` is set,
        the original stub behavior when it isn't (so every caller that
        hasn't wired one — old tests, a not-yet-upgraded caller — keeps
        working unchanged). The schema gives Knowledge nodes exactly one
        exit (`fallback`) — this doesn't add a second one; found-vs-not-
        found is expressed as grounding context for whatever comes next
        (typically a conversation node's system prompt, see
        `_system_with_knowledge`) plus a `_knowledge_found` variable a
        Decision node can optionally branch on if a flow author wants
        real branching instead of just better-grounded prose."""
        if self.knowledge_searcher is None:
            trace.append(f"knowledge:{node.id} (stub — no knowledge base yet, taking fallback)")
            return node.fallback

        last_user_message = next(
            (h["content"] for h in reversed(state.history) if h["role"] == "user"), ""
        )
        try:
            snippets = await self.knowledge_searcher.search(collections=node.collections, query=last_user_message)
        except Exception:  # noqa: BLE001 - any search failure degrades to "nothing found", never blocks the call
            snippets = []

        if snippets:
            state.variables[_KNOWLEDGE_CONTEXT_VAR] = "\n".join(snippets)
            state.variables[_KNOWLEDGE_FOUND_VAR] = True
            trace.append(f"knowledge:{node.id} (found {len(snippets)} snippet(s))")
        else:
            state.variables[_KNOWLEDGE_CONTEXT_VAR] = None
            state.variables[_KNOWLEDGE_FOUND_VAR] = False
            trace.append(f"knowledge:{node.id} (no match)")
        return node.fallback

    async def _run_lookup_node(self, node: LookupNode, state: EngineState, trace: list[str]) -> str:
        """Phase 7 §4: the real-time API-lookup node — "do you have a room
        for 2 on August 20th?" hitting a tenant's own system mid-call.
        `on_error` is required on the node (enforced by the schema) and
        taken for *any* failure of the underlying call, deliberately not
        narrowed to a specific exception type — a tenant-configured
        integration can fail in whatever way its own stack fails, and every
        failure mode must degrade the same way: never hang the call."""
        if self.lookup_executor is None:
            trace.append(f"lookup:{node.id} (stub — no lookup executor configured, taking on_error)")
            return node.on_error

        request = self._render_action_payload(node.request_template, state)
        try:
            response = await self.lookup_executor.call(
                connector_id=node.connector_id,
                operation=node.operation,
                request=request,
                timeout_seconds=node.timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - see docstring: any failure -> on_error, never a hang
            trace.append(f"lookup:{node.id} failed ({exc}) — taking on_error")
            return node.on_error

        for response_field, var_name in node.response_mapping.items():
            found, value = _resolve_response_path(response, response_field)
            if found:
                state.variables[var_name] = value
        trace.append(f"lookup:{node.id} ok -> {node.to}")
        return node.to

    def _system_with_knowledge(self, system: str, state: EngineState) -> str:
        context = state.variables.get(_KNOWLEDGE_CONTEXT_VAR)
        if not context:
            return system
        return f"{system}\n\nRelevant information you can use to answer the caller, if applicable:\n{context}"

    def _validate_extracted(self, name: str, value: Any) -> Any:
        """Code-side validation of an LLM-extracted value against its
        declared type — the model is asked nicely to follow the contract
        (see `_collect_field_hint`) but never trusted. An invalid value is
        discarded (returns None) so the caller's satisfied-check treats the
        field as still uncollected and the existing loop naturally re-asks
        — no new control flow needed for "the model got it wrong". Thin
        wrapper over the module-level `validate_typed_value` (Phase 8,
        document/Phases/phase-8-integration-studio-and-forms.md §6) so
        Backend/api's post-call structured-extraction task validates
        against the exact same rules as a live in-call collection turn,
        not a second hand-rolled copy of them."""
        return validate_typed_value(self._variable_defs.get(name), value)

    def _is_collected(self, name: str, state: EngineState) -> bool:
        if state.variables.get(name) is None:
            return False
        var = self._variable_defs.get(name)
        if var is not None and var.confirm and name not in state.confirmed:
            return False
        return True

    def _is_collected_all(self, names: list[str], state: EngineState) -> bool:
        return all(self._is_collected(n, state) for n in names)

    def _next_confirmation_needed(
        self, names: list[str], state: EngineState, *, exclude: str | None
    ) -> str | None:
        for name in names:
            if name == exclude or state.variables.get(name) is None:
                continue
            var = self._variable_defs.get(name)
            if var is not None and var.confirm and name not in state.confirmed:
                return name
        return None

    def _confirmation_question(self, name: str, state: EngineState) -> str:
        var = self._variable_defs.get(name)
        label = var.label if var and var.label else name.replace("_", " ")
        value = state.variables.get(name)
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        return f"Just to confirm — {label}: {value}. Is that right?"

    async def _resolve_confirmation(
        self, name: str, user_message: str, state: EngineState, trace: list[str]
    ) -> None:
        confirmed_yes = await self._classify_yes_no(user_message, state)
        state.pending_confirmation = None
        if confirmed_yes:
            if name not in state.confirmed:
                state.confirmed.append(name)
            trace.append(f"confirm:{name} accepted")
        else:
            state.variables[name] = None
            trace.append(f"confirm:{name} rejected — will re-ask")

    async def _classify_yes_no(self, user_message: str, state: EngineState) -> bool:
        cleaned = user_message.strip().lower().strip(".!,")
        if cleaned in _YES_WORDS or any(cleaned.startswith(w) for w in _YES_WORDS):
            return True
        if cleaned in _NO_WORDS or any(cleaned.startswith(w) for w in _NO_WORDS):
            return False
        classified = await self.llm.complete(
            system=(
                "The assistant just read a piece of information back to the caller and asked "
                "them to confirm it's correct. Classify the caller's most recent reply as "
                "exactly one word: 'yes' if they confirmed it, 'no' if they rejected or "
                "corrected it."
            ),
            messages=state.history[-4:],
        )
        return classified.strip().lower().startswith("y")

    def _collect_field_hint(self, name: str) -> str:
        return collect_field_hint(name, self._variable_defs.get(name))

    def _persona(self, state: EngineState) -> str:
        return render_template(
            self.flow.settings.persona_prompt, state.variables, tenant_name=self.tenant_name
        )

    async def _ambient_knowledge(self, state: EngineState) -> str:
        """Per-turn KB grounding for conversation nodes (2026-07-17): search
        the flow's `settings.knowledge_collections` with the caller's last
        message so mid-intake questions ("who are the coaches?", "what are
        the fees?") get answers grounded in the tenant's own documents, not
        just the persona's quick facts. Fail-soft and empty-safe: no
        searcher, no collections, no user turn, or a search error all mean
        no extra prompt text — never a broken turn."""
        collections = self.flow.settings.knowledge_collections
        if not collections or self.knowledge_searcher is None:
            return ""
        last_user = next((m for m in reversed(state.history) if m.get("role") == "user"), None)
        if last_user is None or not last_user.get("content", "").strip():
            return ""
        try:
            chunks = await self.knowledge_searcher.search(
                collections=collections, query=last_user["content"]
            )
        except Exception:  # noqa: BLE001 - grounding is best-effort decoration
            return ""
        if not chunks:
            return ""
        joined = "\n---\n".join(chunks[:3])
        return (
            "\n\nBUSINESS INFORMATION (from the business's own documents — answer the "
            "caller's questions from this when relevant, then continue the conversation; "
            "never invent details beyond it):\n" + joined
        )

    async def _llm_turn(self, node: ConversationNode, state: EngineState) -> tuple[str, dict[str, Any]]:
        persona = self._persona(state)
        if node.collect:
            fields = ", ".join(self._collect_field_hint(c) for c in node.collect)
            # The model only ever sees the last N history messages — on a
            # long intake (9 fields ≈ 15+ messages) the earliest answers
            # slide out of that window, and without the state summary below
            # the model re-asks them from scratch (live 2026-07-17: agent
            # collected 7 details flawlessly, then restarted at "could I get
            # your name please?"). The engine's variables dict is the source
            # of truth; showing it to the model each turn makes re-asking a
            # prompt violation instead of an inevitability.
            collected = {k: v for k, v in state.variables.items() if k in node.collect}
            missing = [c for c in node.collect if c not in collected]
            progress = (
                "ALREADY COLLECTED (never ask for these again): "
                + (json.dumps(collected, ensure_ascii=False) if collected else "none yet")
                + ". STILL NEEDED (ask for these, one at a time): "
                + (", ".join(missing) if missing else "nothing — wrap up")
                + "."
            )
            system = (
                f"{persona}\n\nCurrent objective: {node.objective}. You are trying to collect "
                f"these details from the caller: {', '.join(node.collect)}.\n"
                f"{progress}\n"
                "If a detail you asked for was not understood, briefly acknowledge you may "
                "have misheard and rephrase the question differently — never repeat the "
                "same wording twice.\n\n"
                "Reply with strict JSON only — no markdown fences, no text before or "
                "after the JSON object, and never repeat your reply outside it: "
                f'{{"reply": "<what you say to the caller>", "variables": {{{fields}}}}}'
            )
        else:
            system = (
                f"{persona}\n\nCurrent objective: {node.objective}.\n\n"
                "Reply with strict JSON only — no markdown fences, no text before or "
                'after the JSON object: {"reply": "<what you say to the caller>"}'
            )
        system += await self._ambient_knowledge(state)
        system += _caller_language_directive(state)
        raw = await self.llm.complete(system=self._system_with_knowledge(system, state), messages=state.history[-10:])
        return self._parse_turn_json(raw, node.collect)

    async def _llm_opening(self, node: ConversationNode, state: EngineState) -> str:
        persona = self._persona(state)
        system = (
            f"{persona}\n\nCurrent objective: {node.objective}\n\n"
            "Say one short opening line to the caller to start this part of the conversation. "
            "Reply with plain text only, no JSON."
        )
        raw = await self.llm.complete(
            system=self._system_with_knowledge(system, state), messages=state.history[-6:]
        )
        return raw.strip()

    @staticmethod
    def _parse_turn_json(raw: str, collect: list[str]) -> tuple[str, dict[str, Any]]:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:]
        # Candidate JSON payloads, most-faithful first. Beyond the plain
        # contract shape, some models (observed live with Claude Haiku,
        # 2026-07-12) prepend the spoken reply as prose and *then* attach the
        # JSON in a ```-fence — the old parser only stripped a fence at the
        # very start, so the whole blob (prose + JSON) fell through to the
        # repair path and got read aloud to the caller, JSON braces and all.
        candidates = [cleaned]
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
        if fenced:
            candidates.append(fenced.group(1))
        first_brace, last_brace = raw.find("{"), raw.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            candidates.append(raw[first_brace : last_brace + 1])
        for candidate in candidates:
            try:
                data = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            reply = str(data.get("reply", "")).strip()
            if not reply:
                # A parsed object with no usable reply: fall back to the text
                # *outside* the JSON if there is any, never the JSON itself.
                prose = raw[:first_brace].strip() if first_brace != -1 else ""
                reply = prose or raw.strip()
            raw_vars = data.get("variables", {})
            variables = raw_vars if isinstance(raw_vars, dict) else {}
            return reply, {k: v for k, v in variables.items() if k in collect}
        # Repair path: no parseable JSON anywhere — treat the whole reply as
        # user-facing text rather than failing the conversation outright.
        return raw.strip(), {}

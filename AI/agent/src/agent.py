"""Intelzo voice agent entrypoint.

Forked from livekit-examples/agent-starter-python (MIT). Deviates from the
upstream template as follows (see document/Plan/lucky-launching-pond.md
Milestone A plan for full rationale):

1. Uses direct Sarvam provider plugin instances, built by
   `intelzo_providers.pipeline.build_pipeline(cfg)`, instead of LiveKit's
   hosted `inference.*` gateway classes for STT/LLM/TTS — we call Sarvam
   directly rather than proxying through LiveKit's hosted inference gateway.
2. Drops the upstream `ai_coustics` background-voice-cancellation /
   noise-cancellation plugin for this milestone to keep the dependency set
   and first-run model-download footprint minimal while proving out the
   core Sarvam pipeline. TODO(next milestone): reconsider re-adding via
   room_io.AudioInputOptions(noise_cancellation=...).
3. `inference.TurnDetector` IS kept — it's LiveKit's own turn-detection
   model (cloud-with-local-fallback), not a Sarvam-equivalent pipeline
   stage, and runs fully locally (no LiveKit credentials) whenever the
   process isn't running under LiveKit Cloud hosting/dev mode — the case
   for `console` mode. `version="v1-mini"` is pinned explicitly so turn
   detection always resolves locally, consistent with "we call Sarvam
   directly, not LiveKit's hosted inference gateway" even once deployed
   against a self-hosted LiveKit server in a later milestone.
4. `_load_runtime_config(entry_point, tenant_id)` fetches from Backend/api's
   GET /runtime-config when BACKEND_URL is set (document/Phases/
   phase-2-multitenant-backend.md §4). When BACKEND_URL is unset it falls
   back to the local runtime_config.demo.json, so tests/test_agent.py and
   ad-hoc scripts don't need a backend running. `entry_point`/`tenant_id`
   come from `CallContext.from_room()` — real per-call routing (Phase 4,
   document/Phases/phase-4-telephony-and-sip.md §4): whoever creates the
   LiveKit room (the telephony gateway for PSTN, `/embed-tokens`
   best-effort for web-embed) sets room metadata; this replaces the old
   hardcoded TENANT_ID/ENDPOINT_ID constants for every call path that
   provides it, falling back to those constants only when no room metadata
   exists (console mode, ad-hoc dispatch).
5. Call lifecycle + usage-event reporting (phase-2 doc §5) via
   backend_client.BackendClient, only when BACKEND_URL is set — same
   fallback logic as the config fetch, so console-mode/local runs don't
   require a backend for a demo conversation. Usage is metered from
   AgentSession's own `metrics_collected` events (STTMetrics.audio_duration,
   TTSMetrics.characters_count, LLMMetrics.total_tokens) rather than
   wrapping each provider instance by hand — the SDK already computes and
   emits exactly what phase-2 doc §5 asks us to report.
6. Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
   §2): workflow-type flows run live via `WorkflowAssistant`, which
   overrides `Agent.llm_node` to drive `packages/flow-engine`'s `Engine`
   instead of the SDK's own LLM-driven turn loop — the same "speak text
   directly, bypass the LLM" trick prompt-type flows already use for their
   greeting (`session.say(_flow_greeting(...))`), just applied to every
   turn via the documented `llm_node` pipeline-node override rather than a
   raw `session.on("user_input_transcribed", ...)` hook, so turn-taking/
   interruptions/history/metrics all keep working exactly as they do for
   prompt-type flows.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from intelzo_flow_engine import Engine, EngineState, render_template
from intelzo_providers.pipeline import build_pipeline
from intelzo_providers.tracing import configure_tracing, end_call_span, record_stage_span, start_call_span
from intelzo_schemas import PromptFlowConfig, RuntimeConfig, WorkflowFlowConfig
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    cli,
    inference,
    metrics,
)
from livekit.agents import (
    llm as llm_base,
)

from backend_client import BackendClient
from workflow_adapters import (
    AnthropicFlowLLM,
    BackendActionDispatcher,
    BackendKnowledgeSearcher,
    BackendLookupExecutor,
    SarvamFlowLLM,
)

logger = logging.getLogger("agent")

load_dotenv(".env.local")
configure_tracing("intelzo-agent")

# Durable, date-rotated local log (set INTELZO_LOG_DIR to enable): every
# call's full call-seq timeline + latency lines survive process restarts,
# unlike the nohup-truncated console logs — the debugging record for "why
# did that call behave that way" (asked for after a week of live-call
# debugging, 2026-07-14). One file per service, rotated at midnight, 14
# days kept (agent.log, agent.log.2026-07-13, ...).
_log_dir = os.environ.get("INTELZO_LOG_DIR", "")
if _log_dir:
    from logging.handlers import TimedRotatingFileHandler

    Path(_log_dir).mkdir(parents=True, exist_ok=True)
    _fh = TimedRotatingFileHandler(
        Path(_log_dir) / "agent.log", when="midnight", backupCount=14, encoding="utf-8"
    )
    _fh.setLevel(logging.INFO)
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(_fh)

# Phase 2 has per-tenant data now, but not yet per-call *routing* (that's
# telephony/portal, later phases) — hardcode the one demo tenant+endpoint
# that Backend/api's scripts/seed.py also seeds. DEMO_TENANT_ID matches
# seed.py's DEMO_TENANT_ID exactly (a fixed UUID, not a random one).
TENANT_ID = "00000000-0000-0000-0000-000000000001"
ENDPOINT_ID = "web_default"  # this is the entry_point value, not a DB id

_DEMO_RUNTIME_CONFIG_PATH = Path(__file__).parent / "runtime_config.demo.json"


def _backend_url() -> str | None:
    return os.environ.get("BACKEND_URL")


# Matches Backend/api's settings.service_token default — override both via
# env var together outside dev.
SERVICE_TOKEN = os.environ.get("SERVICE_TOKEN", "dev-only-service-token-change-in-production")


# Mid-call language adaptation (2026-07-12): with STT on saarika's
# language="unknown" auto-detect, the caller may speak English, Hindi, or
# Tamil (or mix) and the transcript comes back in native script — but the
# TTS target_language_code is fixed at call start. These two helpers close
# that gap: detect the caller's language from the final transcript (script
# ranges are unambiguous for hi/ta; Latin text stays on the current target,
# which keeps romanized code-mix like "unga phone number sollunga" on
# whatever voice-language the call is already in) and retarget the TTS so
# the agent *speaks* the language Haiku will reply in.
_SCRIPT_RANGES = (
    (0x0B80, 0x0BFF, "ta-IN"),  # Tamil
    (0x0900, 0x097F, "hi-IN"),  # Devanagari
)

# The languages a call is allowed to retarget its voice to — the brand's
# supported set, not everything saarika can detect (a stray detection of a
# fourth language shouldn't flip the agent's voice).
_ADAPTIVE_TTS_LANGUAGES = {"en-IN", "hi-IN", "ta-IN"}


def detect_indic_language(text: str) -> str | None:
    """BCP-47 code for the dominant Indic script in `text`, else None."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for lo, hi, code in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    if not counts:
        return None
    return max(counts, key=lambda k: counts[k])


async def _load_runtime_config(entry_point: str, tenant_id: str | None) -> RuntimeConfig:
    backend_url = _backend_url()
    if backend_url:
        async with httpx.AsyncClient(base_url=backend_url, timeout=10.0) as client:
            params: dict[str, str] = {"entry_point": entry_point}
            if tenant_id:
                params["tenant_id"] = tenant_id
            resp = await client.get("/runtime-config", params=params)
            resp.raise_for_status()
            return RuntimeConfig.model_validate(resp.json())

    return RuntimeConfig.model_validate_json(
        _DEMO_RUNTIME_CONFIG_PATH.read_text(encoding="utf-8")
    )


class CallContext:
    """Phase 4 (document/Phases/phase-4-telephony-and-sip.md §4): real
    per-call routing. Whoever explicitly creates the LiveKit room — the
    telephony gateway for PSTN calls, `/embed-tokens` on a best-effort basis
    for the web-embed path — sets room metadata with the dialed/embedded
    `entry_point` (and, when already known, `tenant_id`). Falls back to the
    hardcoded demo tenant/endpoint when no room metadata exists: console
    mode, ad-hoc dispatch, or a LiveKit server predating this fix — the
    exact gap agent.py's own module docstring flagged as deferred."""

    def __init__(
        self,
        entry_point: str,
        tenant_id: str | None,
        caller_id: str | None,
        callee_id: str | None,
        direction: str = "inbound",
        call_id: str | None = None,
    ) -> None:
        self.entry_point = entry_point
        self.tenant_id = tenant_id
        self.caller_id = caller_id
        self.callee_id = callee_id
        self.direction = direction
        # Set only for outbound PSTN calls — Backend/api's /outbound-calls
        # already created this Call row (for immediate queued/ringing
        # visibility to the API caller) before Plivo ever rang; the gateway
        # threads it through room metadata so the agent attaches to that
        # same row instead of creating a duplicate one via start_call().
        self.call_id = call_id

    @classmethod
    def from_room(cls, ctx: JobContext) -> CallContext:
        # `ctx.room` (the rtc.Room) has no metadata until ctx.connect() —
        # and this runs *before* connect, so reading only ctx.room.metadata
        # silently routed every real PSTN call to the demo-tenant fallback
        # below (found live 2026-07-12: callers got the demo clinic's Hindi
        # greeting instead of their dialed number's flow). The dispatched
        # job carries the room's server-side state — metadata included —
        # before any connection exists.
        raw = ctx.job.room.metadata or ctx.room.metadata
        if raw:
            try:
                meta = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                meta = {}
            entry_point = meta.get("entry_point")
            if entry_point:
                return cls(
                    entry_point=entry_point,
                    tenant_id=meta.get("tenant_id"),
                    caller_id=meta.get("caller_id"),
                    callee_id=meta.get("callee_id"),
                    direction=meta.get("direction", "inbound"),
                    call_id=meta.get("call_id"),
                )
        return cls(entry_point=ENDPOINT_ID, tenant_id=TENANT_ID, caller_id=None, callee_id=None)


# provider field values match phase-2 doc §3's usage_events.provider comment
# ('sarvam_stt'|'whisper'|'sarvam_tts'|'indic_tts'|'sarvam_llm') — sarvam
# needs a stage suffix since it serves all three stages; whisper/indic_tts
# don't, since they're single-stage providers.
def _usage_provider_label(stage: str, provider: str) -> str:
    return f"sarvam_{stage}" if provider == "sarvam" else provider


def _adaptive_tts_stream(agent: Agent, text, *, min_latin_chars: int = 24):
    """Wraps a reply's text stream so the TTS speaks the language the reply
    is *actually written in* — buffer just enough text to detect its script,
    retarget the session TTS via `update_options`, then stream on.

    Detecting from the agent's own reply (not the caller's transcript) is
    deliberate: saarika's per-utterance language ID over 8kHz phone audio is
    unreliable for short utterances (observed live 2026-07-12: Tamil speech
    tagged Malayalam, then Odia), but the reply text the LLM produced is
    ground truth for what the voice is about to say. Indic script decides
    instantly; a Latin-only prefix of `min_latin_chars` decides en-IN."""

    async def _gen():
        update = getattr(agent.session.tts, "update_options", None)
        if update is None:
            async for chunk in text:
                yield chunk
            return

        def _retarget(language: str) -> None:
            if language not in _ADAPTIVE_TTS_LANGUAGES:
                return
            if getattr(agent, "_tts_reply_language", None) == language:
                return
            try:
                update(target_language_code=language)
            except Exception:
                logger.exception("failed to retarget TTS language to %s", language)
                return
            agent._tts_reply_language = language
            logger.info("reply language %s — TTS retargeted", language)

        def _mostly_ascii(s: str) -> bool:
            # en-IN retargeting must require genuinely-Latin text: a reply in
            # an unsupported script (e.g. Gurmukhi from upstream STT noise)
            # is neither Tamil/Hindi nor English — leave the current voice.
            return bool(s) and sum(ch.isascii() for ch in s) / len(s) > 0.8

        buffered: list[str] = []
        decided = False
        async for chunk in text:
            if decided:
                yield chunk
                continue
            buffered.append(chunk)
            joined = "".join(buffered)
            lang = detect_indic_language(joined)
            if lang is None and len(joined) >= min_latin_chars and _mostly_ascii(joined):
                lang = "en-IN"
            if lang:
                _retarget(lang)
                decided = True
                for piece in buffered:
                    yield piece
                buffered = []
        if buffered:  # reply shorter than the Latin threshold
            tail = "".join(buffered)
            lang = detect_indic_language(tail) or ("en-IN" if _mostly_ascii(tail) else None)
            if lang:
                _retarget(lang)
            for piece in buffered:
                yield piece

    return _gen()


class Assistant(Agent):
    def __init__(self, cfg: RuntimeConfig, llm_instance) -> None:
        assert isinstance(cfg.flow, PromptFlowConfig)
        super().__init__(
            llm=llm_instance,
            instructions=cfg.flow.system_prompt,
        )

    async def tts_node(self, text, model_settings):
        return Agent.default.tts_node(self, _adaptive_tts_stream(self, text), model_settings)

    # To add tools, use the @function_tool decorator, e.g.:
    # @function_tool
    # async def lookup_weather(self, context: RunContext, location: str):
    #     """Use this tool to look up current weather information in the given location."""
    #     return "sunny with a temperature of 70 degrees."


def _last_user_text(chat_ctx: llm_base.ChatContext) -> str:
    for item in reversed(chat_ctx.items):
        if isinstance(item, llm_base.ChatMessage) and item.role == "user":
            return item.text_content or ""
    return ""


class WorkflowAssistant(Agent):
    """Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    §2): live voice execution of workflow-type flows. Overrides `llm_node` —
    the SDK's own documented seam for "customize how the LLM is used" — to
    drive `Engine.step()` instead of a real LLM turn; `Engine`'s own
    `LLMClient`/`KnowledgeSearcher`/`LookupExecutor`/`ActionDispatcher` seams
    (wired in by the caller, see `_build_workflow_engine`) are what make
    Knowledge/Lookup/Action nodes real instead of stubs. `llm=None`: nothing
    here ever calls the default `llm_node` this would otherwise back —
    control flow is entirely `Engine`'s, per the "LLM inside guardrails"
    design `packages/flow-engine` already documents.

    `engine_state` starts `None` and is set by `start_engine()` (called
    once, externally, after the greeting is spoken — mirroring exactly
    where `Assistant`'s prompt-type flow greeting already happens) rather
    than in `on_enter()`: `on_enter` runs as part of `session.start()`,
    which happens *before* `ctx.connect()` in this file's existing call
    order, and nothing has verified TTS audio can actually reach the room
    that early — keeping the same proven ordering avoids finding out during
    a live call for zero benefit either way.

    `llm_instance` is passed through only to satisfy the SDK's own
    `self.llm is not None` guard in `AgentActivity._generate_reply` (raises
    before ever reaching `llm_node` otherwise) — it is never actually
    invoked; `llm_node`'s override is unconditional."""

    def __init__(self, engine: Engine, llm_instance) -> None:
        super().__init__(
            instructions="Workflow-driven conversation — see llm_node override.",
            llm=llm_instance,
            # Preemptive generation speculatively calls llm_node on an
            # interim (not-yet-final) transcript to shave latency, then
            # reconciles once the real transcript lands — safe when the
            # LLM call is a stateless function of its input, which a real
            # LLM completion is. Engine.step() is not: it mutates
            # EngineState (appends history, may transition nodes) on every
            # call, so a speculative call and a real call for the same turn
            # would corrupt state, not just waste an API call. Disabled
            # here only — prompt-type flows keep the session-level default.
            turn_handling=TurnHandlingOptions(preemptive_generation={"enabled": False}),
        )
        self._engine = engine
        self.engine_state: EngineState | None = None

    async def start_engine(self) -> str:
        result = await self._engine.start()
        self.engine_state = result.state
        return result.reply

    async def llm_node(self, chat_ctx: llm_base.ChatContext, tools: list, model_settings) -> str:
        assert self.engine_state is not None, "start_engine() must run before the first turn"
        user_text = _last_user_text(chat_ctx)
        # Once the flow has ended, Engine.step() raises by contract ("call
        # already ended") — correct for the text simulator, but live it made
        # the agent permanently mute for the rest of the call (observed
        # 2026-07-12: caller asked "Are you still there?" into silence after
        # a completed booking). Keep conversing gracefully instead.
        if self.engine_state.done:
            return await self._post_flow_reply(user_text)
        # Step on a copy and commit only on completion: the SDK cancels
        # llm_node mid-await when the caller barges in, and Engine.step()
        # mutates the passed state in place — a cancelled step would
        # otherwise leave half-applied history (replies the caller never
        # heard), which reads back as the agent repeating itself.
        working = EngineState.from_dict(self.engine_state.to_dict())
        result = await self._engine.step(working, user_text)
        self.engine_state = result.state
        return result.reply

    async def _post_flow_reply(self, user_text: str) -> str:
        assert self.engine_state is not None
        persona = render_template(
            self._engine.flow.settings.persona_prompt,
            self.engine_state.variables,
            tenant_name=self._engine.tenant_name,
        )
        system = (
            f"{persona}\n\nThe booking conversation has already concluded successfully. "
            "Reply briefly and warmly (one short sentence): answer simple follow-up "
            "questions, and if the caller is wrapping up or says goodbye, wish them well."
        )
        messages = [*self.engine_state.history[-6:], {"role": "user", "content": user_text}]
        reply = await self._engine.llm.complete(system=system, messages=messages)
        self.engine_state.history.append({"role": "user", "content": user_text})
        self.engine_state.history.append({"role": "assistant", "content": reply})
        return reply

    async def tts_node(self, text, model_settings):
        return Agent.default.tts_node(self, _adaptive_tts_stream(self, text), model_settings)


def _build_workflow_engine(
    cfg: RuntimeConfig, backend: BackendClient | None, call_id: str | None
) -> Engine:
    assert isinstance(cfg.flow, WorkflowFlowConfig)
    # The engine's turn LLM follows the tenant's own llm_provider choice —
    # previously always SarvamFlowLLM regardless of config, which silently
    # put Sarvam's 4–13s TTFT back into every live workflow turn even for
    # tenants configured on Claude (found live 2026-07-12).
    llm_params = cfg.llm.params
    if cfg.llm.provider == "anthropic":
        flow_llm = AnthropicFlowLLM(
            model=llm_params.get("model", "claude-haiku-4-5"),
            temperature=llm_params.get("temperature", 0.4),
        )
    else:
        flow_llm = SarvamFlowLLM(
            model=llm_params.get("model", "sarvam-30b"), temperature=llm_params.get("temperature", 0.4)
        )
    return Engine(
        cfg.flow,
        flow_llm,
        tenant_name=cfg.tenant_name,
        # None when no backend is configured (console/local-fallback mode,
        # same story as call-lifecycle/usage reporting above) — Engine's
        # own seams already fall back to their original stub/dry-run
        # behavior when a seam is None, so this degrades the same way every
        # other backend-optional feature in this file already does.
        knowledge_searcher=BackendKnowledgeSearcher(backend) if backend else None,
        lookup_executor=BackendLookupExecutor(backend, call_id=call_id) if backend else None,
        action_dispatcher=BackendActionDispatcher(backend, call_id=call_id) if backend else None,
    )


server = AgentServer()


# No agent_name: registering a *named* agent puts the worker in explicit-
# dispatch mode, where it only joins rooms that request that agent by name —
# and nothing in this system (telephony gateway, embed tokens) issues such a
# dispatch, so a named agent never joins any call (found live on the first
# real PSTN call, 2026-07-12: bridge + caller audio in the room, agent
# absent). Unnamed = automatic dispatch to every new room, which is correct
# here: every room in this deployment is a call.
@server.rtc_session()
async def intelzo_agent(ctx: JobContext) -> None:
    call_context = CallContext.from_room(ctx)

    try:
        cfg = await _load_runtime_config(call_context.entry_point, call_context.tenant_id)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            # Unknown DID / unconfigured endpoint (document/Phases/
            # phase-4-telephony-and-sip.md §8's "unknown DID" test case).
            # Correctly rejects and hangs up rather than crashing — a
            # *spoken* rejection message needs a fallback TTS pipeline
            # bootstrapped without a resolved RuntimeConfig, which isn't
            # built yet (see TODO.md); logged clearly so it's an alertable
            # event, not a silent failure.
            logger.warning(
                "rejecting call for unknown entry_point=%r (room=%s)",
                call_context.entry_point,
                ctx.room.name,
            )
            await ctx.connect()
            return
        raise

    ctx.log_context_fields = {
        "room": ctx.room.name,
        "tenant_id": cfg.tenant_id,
        "endpoint_id": cfg.endpoint_id,
    }
    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §3): one span for the whole call, regardless of whether Backend/api
    # is configured — tracing and usage reporting are independent concerns.
    call_otel_span = start_call_span(tenant_id=cfg.tenant_id, endpoint_id=cfg.endpoint_id)
    # Transcript items report started_ms *relative to this instant* —
    # `transcripts.started_ms` is an int32 column meaning "offset into the
    # call", and epoch milliseconds overflow it (found live 2026-07-12:
    # every transcript-batch upload 500'd with asyncpg OverflowError).
    call_started_at = time.time()

    stt_instance, llm_instance, tts_instance = build_pipeline(cfg)

    session = AgentSession(
        stt=stt_instance,
        tts=tts_instance,
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(version="v1-mini"),
            # The semantic turn detector supports Hindi but NOT Tamil — for
            # unsupported languages its confidence stays low and endpointing
            # drifts toward max_delay on every turn, which callers hear as
            # dead air (observed live 2026-07-12; market guidance treats
            # >1.5s gaps as broken). Tighter bounds trade a little
            # cut-off-risk for consistently snappy turns.
            endpointing={"min_delay": 0.4, "max_delay": 1.2},
        ),
        preemptive_generation=True,
    )

    # --- call-sequence log ---------------------------------------------
    # One greppable INFO line per conversational event ("call-seq"), with
    # seconds since call start — enough to reconstruct the entire call
    # timeline from the log alone: what was heard, what was said, how long
    # each stage took, and whether the caller barged in (an agent
    # speaking→listening transition while a reply was still playing).
    def _seq(event: str, detail: str = "") -> None:
        logger.info("call-seq +%06.2fs %s %s", time.time() - call_started_at, event, detail)

    session.on(
        "user_input_transcribed",
        lambda ev: _seq("user_said", f"lang={ev.language} text={ev.transcript!r}") if ev.is_final else None,
    )
    session.on(
        "conversation_item_added",
        lambda ev: _seq(
            "item_added",
            f"role={getattr(ev.item, 'role', '?')} text={(getattr(ev.item, 'text_content', '') or '')[:160]!r}",
        ),
    )
    session.on("agent_state_changed", lambda ev: _seq("agent_state", f"{ev.old_state}->{ev.new_state}"))
    session.on("user_state_changed", lambda ev: _seq("user_state", f"{ev.old_state}->{ev.new_state}"))
    session.on(
        "speech_created",
        lambda ev: _seq("speech_created", f"source={getattr(ev, 'source', '?')}"),
    )

    # Mid-call language adaptation happens in the agents' tts_node override
    # (`_adaptive_tts_stream`): the voice follows the language each reply is
    # actually written in. An earlier approach retargeted on the *caller's*
    # transcript language instead — abandoned because saarika's per-utterance
    # language ID over phone audio misfires on short utterances (Tamil
    # tagged as Malayalam/Odia live, 2026-07-12), flip-flopping the voice.

    backend_url = _backend_url()
    backend: BackendClient | None = None
    call_id: str | None = None
    if backend_url:
        backend = BackendClient(
            base_url=backend_url, service_token=SERVICE_TOKEN, tenant_id=cfg.tenant_id
        )
        if call_context.call_id:
            call_id = call_context.call_id
        else:
            call_id = await backend.start_call(
                endpoint_id=cfg.endpoint_id,
                direction=call_context.direction,
                room=ctx.room.name,
                caller_id=call_context.caller_id,
                callee_id=call_context.callee_id,
            )
        ctx.log_context_fields["call_id"] = call_id
        call_otel_span.set_attribute("call_id", call_id)

    workflow_assistant: WorkflowAssistant | None = None
    if isinstance(cfg.flow, WorkflowFlowConfig):
        workflow_assistant = WorkflowAssistant(_build_workflow_engine(cfg, backend, call_id), llm_instance)

    # asyncio.create_task() only holds a *weak* reference to the task —
    # without keeping one ourselves, the task can be garbage-collected
    # mid-flight and the usage-event POST silently never happens.
    background_tasks: set[asyncio.Task] = set()

    def _on_metrics_collected(ev: MetricsCollectedEvent) -> None:
        m = ev.metrics
        # Latency decomposition, one line per stage per turn — together with
        # the call-seq lines this makes "where did the silence come from"
        # answerable from the log alone: EOU delay (how long endpointing
        # waited after the caller stopped) + LLM ttft + TTS ttfb ≈ the gap
        # the caller hears. InterruptionMetrics = barge-in occurrences.
        if isinstance(m, metrics.EOUMetrics):
            _seq("latency-eou", f"end_of_utterance_delay={m.end_of_utterance_delay:.2f}s transcription_delay={m.transcription_delay:.2f}s")
            return
        if isinstance(m, metrics.InterruptionMetrics):
            _seq("barge-in", f"{m}")
            return
        if isinstance(m, metrics.LLMMetrics):
            _seq("latency-llm", f"ttft={m.ttft:.2f}s duration={m.duration:.2f}s tokens={m.total_tokens}")
        elif isinstance(m, metrics.TTSMetrics):
            _seq("latency-tts", f"ttfb={m.ttfb:.2f}s duration={m.duration:.2f}s")
        if isinstance(m, metrics.STTMetrics):
            provider = _usage_provider_label("stt", cfg.stt.provider)
            metric_name, quantity = "stt_seconds", m.audio_duration
            record_stage_span(
                "stt", provider=cfg.stt.provider, duration=m.duration,
                start_time_unix=m.timestamp, parent=call_otel_span,
            )
        elif isinstance(m, metrics.TTSMetrics):
            provider = _usage_provider_label("tts", cfg.tts.provider)
            metric_name, quantity = "tts_characters", float(m.characters_count)
            record_stage_span(
                "tts", provider=cfg.tts.provider, duration=m.duration,
                start_time_unix=m.timestamp, parent=call_otel_span, extra={"ttfb_s": m.ttfb},
            )
        elif isinstance(m, metrics.LLMMetrics):
            provider = _usage_provider_label("llm", cfg.llm.provider)
            metric_name, quantity = "llm_tokens", float(m.total_tokens)
            # ttft_s is exactly the metric HANDOVER.md §4's still-open Sarvam
            # LLM-latency investigation needs, now visible per call in a trace.
            record_stage_span(
                "llm", provider=cfg.llm.provider, duration=m.duration,
                start_time_unix=m.timestamp, parent=call_otel_span, extra={"ttft_s": m.ttft},
            )
        else:
            return
        if backend is None:
            return
        task = asyncio.create_task(
            backend.send_usage_event(
                call_id,
                provider=provider,
                metric=metric_name,
                quantity=quantity,
                occurred_at=datetime.now(UTC).isoformat(),
            )
        )
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)

    session.on("metrics_collected", _on_metrics_collected)

    async def _on_shutdown() -> None:
        end_call_span(call_otel_span)
        if backend is None:
            return
        transcript_items = [
            {
                "seq": i,
                "speaker": "agent" if item.role == "assistant" else "user",
                "text": item.text_content or "",
                "started_ms": max(0, int((item.created_at - call_started_at) * 1000)),
            }
            for i, item in enumerate(session.history.items)
            if isinstance(item, llm_base.ChatMessage) and item.role in ("assistant", "user")
        ]
        await backend.send_transcripts(call_id, transcript_items)
        # Phase 7 §6c: report whatever the workflow's EngineState ended up
        # with, however the call actually ended — a mid-flow hangup still
        # persists everything collected up to that point, since this reads
        # state as it stands right now, not a "flow completed" flag. Filtered
        # to tenant-*declared* variables only: EngineState.variables also
        # carries engine-internal bookkeeping (`_knowledge_context`,
        # `_knowledge_found`, see packages/flow-engine) that Backend/api's
        # capture validation would otherwise reject as an undeclared field.
        captured_variables = None
        if workflow_assistant is not None and workflow_assistant.engine_state is not None:
            assert isinstance(cfg.flow, WorkflowFlowConfig)
            declared_names = {v.name for v in cfg.flow.variables}
            captured_variables = {
                k: v for k, v in workflow_assistant.engine_state.variables.items() if k in declared_names
            }
        await backend.end_call(
            call_id,
            status="completed",
            ended_at=datetime.now(UTC).isoformat(),
            captured_variables=captured_variables,
            call_flow_id=cfg.call_flow_id or None,
        )
        await backend.aclose()

    ctx.add_shutdown_callback(_on_shutdown)

    agent: Agent = workflow_assistant if workflow_assistant is not None else Assistant(cfg, llm_instance)
    await session.start(agent=agent, room=ctx.room)
    await ctx.connect()

    if backend is not None and call_id is not None:
        await backend.mark_answered(call_id, answered_at=datetime.now(UTC).isoformat())

    if workflow_assistant is not None:
        # Runs Engine.start() and speaks its greeting — the workflow
        # equivalent of the line below, at the same call-site position
        # (after connect/mark_answered) for the same reason: session.say()
        # here is proven to work; on_enter() (which runs earlier, inside
        # session.start(), before ctx.connect()) isn't (see
        # WorkflowAssistant's docstring).
        session.say(await workflow_assistant.start_engine())
    else:
        # Proactive greeting, spoken verbatim via TTS (bypasses the LLM) so
        # the configured flow.greeting is actually exercised.
        assert isinstance(cfg.flow, PromptFlowConfig)
        session.say(cfg.flow.greeting)


if __name__ == "__main__":
    cli.run_app(server)

"""Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
§2) — `WorkflowAssistant` end-to-end, fully offline (no SARVAM_API_KEY, no
network, no LiveKit room): `AgentSession()` with no stt/tts + `session.run()`
drives the same `llm_node` pipeline hook a live call does, via text input
instead of audio — the analogous offline harness to
`AI/providers/tests/test_pipeline.py` for the provider-selection wiring.
This is the direct regression test for the `NotImplementedError` Phase 7
removed from `agent.py`.
"""

from __future__ import annotations

import json

import pytest
from intelzo_flow_engine import Engine
from intelzo_flow_engine.testing import FakeActionDispatcher, FakeKnowledgeSearcher, FakeLLM, FakeLookupExecutor
from intelzo_schemas import WorkflowFlowConfig
from livekit.agents import AgentSession, llm

from agent import WorkflowAssistant


class _NeverCalledLLM(llm.LLM):
    """`WorkflowAssistant.llm_node`'s override never delegates to the base
    `Agent.default.llm_node` (which would call this) — but the SDK's own
    `AgentActivity._generate_reply` hard-checks `self.llm is not None`
    before even reaching `llm_node`, so *something* has to be passed. This
    stub raises if it's ever actually called, proving the override path
    was taken instead."""

    def chat(self, **kwargs):
        raise AssertionError("the base LLM should never be invoked — llm_node is overridden")


def _booking_flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "You are Riya, a booking assistant for {{tenant_name}}."},
            "variables": [{"name": "customer_name", "description": "Caller's name"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "Hi, thanks for calling {{tenant_name}}!"},
                {
                    "id": "collect",
                    "kind": "conversation",
                    "objective": "Get the caller's name.",
                    "collect": ["customer_name"],
                },
                {"id": "end", "kind": "end", "closing": "Bye {{customer_name}}, see you soon!"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
        }
    )


@pytest.mark.asyncio
async def test_workflow_assistant_speaks_greeting_via_start_engine():
    llm = FakeLLM(responses=["Opening line for collect."])
    engine = Engine(_booking_flow(), llm, tenant_name="Demo Academy")
    assistant = WorkflowAssistant(engine, _NeverCalledLLM())

    async with AgentSession() as session:
        await session.start(assistant)
        greeting = await assistant.start_engine()

    assert "Demo Academy" in greeting
    assert assistant.engine_state is not None
    assert assistant.engine_state.current_node == "collect"


@pytest.mark.asyncio
async def test_workflow_assistant_llm_node_drives_engine_step_end_to_end():
    llm = FakeLLM(
        responses=[
            "What's your name?",
            json.dumps({"reply": "Nice to meet you, Arjun!", "variables": {"customer_name": "Arjun"}}),
        ]
    )
    engine = Engine(_booking_flow(), llm, tenant_name="Demo Academy")
    assistant = WorkflowAssistant(engine, _NeverCalledLLM())

    async with AgentSession() as session:
        await session.start(assistant)
        await assistant.start_engine()

        result = await session.run(user_input="My name is Arjun")
        result.expect.next_event().is_message(role="assistant")
        result.expect.no_more_events()

    assert assistant.engine_state.done
    assert assistant.engine_state.variables["customer_name"] == "Arjun"
    assert assistant.engine_state.outcome_tag == "completed"


@pytest.mark.asyncio
async def test_workflow_assistant_raises_clear_error_if_start_engine_not_called_first():
    llm = FakeLLM(responses=[])
    engine = Engine(_booking_flow(), llm)
    assistant = WorkflowAssistant(engine, _NeverCalledLLM())

    async with AgentSession() as session:
        await session.start(assistant)
        with pytest.raises(AssertionError, match="start_engine"):
            await assistant.llm_node(chat_ctx=session.history, tools=[], model_settings=None)


@pytest.mark.asyncio
async def test_workflow_assistant_wires_knowledge_lookup_action_seams():
    """Not a full live-call test (no LiveKit room/telephony infra exists in
    this environment — see TODO.md) — proves the seams are actually reached
    end-to-end through the same Engine a live call drives, using the same
    fakes packages/flow-engine's own tests use."""
    knowledge = FakeKnowledgeSearcher(results=["We're open 9-6 every day."])
    lookup = FakeLookupExecutor(response={"available": True})
    dispatcher = FakeActionDispatcher()

    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [{"name": "room_available", "type": "boolean"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {
                    "id": "check",
                    "kind": "lookup",
                    "connector_id": "conn_pms",
                    "request_template": {},
                    "response_mapping": {"available": "room_available"},
                    "to": "kb",
                    "on_error": "kb",
                },
                {"id": "kb", "kind": "knowledge", "collections": ["faq"], "fallback": "notify"},
                {
                    "id": "notify",
                    "kind": "action",
                    "action": {"connector_id": "conn_sms", "message": "booked"},
                    "to": "end",
                },
                {"id": "end", "kind": "end", "closing": "Available: {{room_available}}"},
            ],
            "edges": [{"from": "start", "to": "check"}],
        }
    )
    llm = FakeLLM(responses=[])
    engine = Engine(
        flow, llm, knowledge_searcher=knowledge, lookup_executor=lookup, action_dispatcher=dispatcher
    )
    assistant = WorkflowAssistant(engine, _NeverCalledLLM())

    async with AgentSession() as session:
        await session.start(assistant)
        greeting = await assistant.start_engine()

    assert "Available: True" in greeting
    assert len(lookup.calls) == 1
    assert len(dispatcher.calls) == 1
    assert dispatcher.calls[0]["connector_id"] == "conn_sms"

"""Offline tests for WorkflowAssistant's live-call resilience:

1. Post-flow conversation mode — Engine.step() raises on a done flow (the
   simulator's contract); live, that made the agent permanently mute after
   a completed booking (caller: "Are you still there?" into silence,
   2026-07-12). The assistant must keep replying gracefully.
2. Step atomicity — the SDK cancels llm_node mid-await on barge-in, and
   Engine.step() mutates state in place; a cancelled step must not leave
   half-applied history (heard as the agent repeating itself).
"""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from intelzo_flow_engine import Engine, EngineState  # noqa: E402
from intelzo_flow_engine.testing import FakeLLM  # noqa: E402
from intelzo_schemas import WorkflowFlowConfig  # noqa: E402
from livekit.agents import llm as llm_base  # noqa: E402

from agent import WorkflowAssistant  # noqa: E402

pytestmark = pytest.mark.asyncio


def _flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "You are the assistant for {{tenant_name}}."},
            "variables": [{"name": "customer_name", "description": "Caller's name"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "Hi!"},
                {"id": "collect", "kind": "conversation", "objective": "Get the name.", "collect": ["customer_name"]},
                {"id": "end", "kind": "end", "closing": "Bye {{customer_name}}!", "outcome_tag": "done"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
        }
    )


def _chat_ctx(user_text: str) -> llm_base.ChatContext:
    ctx = llm_base.ChatContext()
    ctx.add_message(role="user", content=[user_text])
    return ctx


async def test_post_flow_reply_instead_of_mute():
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "Thanks!", "variables": {"customer_name": "Arjun"}}),
            "You're welcome — see you Saturday!",  # post-flow turn
        ]
    )
    wa = WorkflowAssistant(Engine(_flow(), llm, tenant_name="Chess Academy"), llm_instance=None)
    await wa.start_engine()
    await wa.llm_node(_chat_ctx("I'm Arjun"), [], None)
    assert wa.engine_state.done

    # The flow is done — this used to raise ValueError("already ended") and
    # mute the call. Now it answers via the same flow LLM.
    reply = await wa.llm_node(_chat_ctx("thank you so much"), [], None)
    assert reply == "You're welcome — see you Saturday!"
    # And the post-flow system prompt carries the rendered persona.
    assert "Chess Academy" in llm.calls[-1]["system"]
    assert "already concluded" in llm.calls[-1]["system"]


async def test_cancelled_step_leaves_state_untouched():
    class CancellingEngine:
        """Mutates the passed state (as the real Engine does), then gets
        cancelled — the assistant must have handed it a throwaway copy."""

        def __init__(self):
            self.flow = _flow()
            self.tenant_name = ""
            self.llm = FakeLLM(responses=[])

        async def start(self):
            state = EngineState(current_node="collect", history=[{"role": "assistant", "content": "Hi!"}])
            return SimpleNamespace(reply="Hi!", state=state, trace=[])

        async def step(self, state, user_text):
            state.history.append({"role": "user", "content": user_text})
            state.history.append({"role": "assistant", "content": "half-applied reply"})
            raise asyncio.CancelledError()

    wa = WorkflowAssistant(CancellingEngine(), llm_instance=None)
    await wa.start_engine()
    before = wa.engine_state.to_dict()

    with pytest.raises(asyncio.CancelledError):
        await wa.llm_node(_chat_ctx("hello?"), [], None)

    assert wa.engine_state.to_dict() == before  # no half-applied history

from __future__ import annotations

import json

import pytest
from intelzo_schemas import WorkflowFlowConfig
from intelzo_flow_engine import Engine, render_template
from intelzo_flow_engine.testing import FakeActionDispatcher, FakeKnowledgeSearcher, FakeLLM, FakeLookupExecutor


def _simple_flow(**overrides) -> WorkflowFlowConfig:
    base = dict(
        settings={"persona_prompt": "You are Riya, a receptionist."},
        variables=[{"name": "customer_name", "description": "Caller's name"}],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "Hi, thanks for calling!"},
            {
                "id": "collect",
                "kind": "conversation",
                "objective": "Get the caller's name.",
                "collect": ["customer_name"],
            },
            {"id": "end", "kind": "end", "closing": "Bye {{customer_name}}, thanks!", "outcome_tag": "completed"},
        ],
        edges=[{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
    )
    base.update(overrides)
    return WorkflowFlowConfig.model_validate(base)


@pytest.mark.asyncio
async def test_start_returns_greeting_and_parks_at_conversation_node():
    llm = FakeLLM(responses=["Hi! Opening line for collect."])
    engine = Engine(_simple_flow(), llm)
    result = await engine.start()
    assert "Hi, thanks for calling!" in result.reply
    assert "Opening line for collect" in result.reply
    assert result.state.current_node == "collect"
    assert not result.state.done
    assert result.trace == ["start:start", "conversation:collect (opening)"]


@pytest.mark.asyncio
async def test_step_extracts_variable_and_advances_to_end():
    llm = FakeLLM(
        responses=[
            "Opening line.",  # start()'s auto-advance opening for `collect`
            json.dumps({"reply": "Nice to meet you, Arjun!", "variables": {"customer_name": "Arjun"}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    result = await engine.step(started.state, "My name is Arjun")
    assert "Nice to meet you, Arjun!" in result.reply
    assert "Bye Arjun, thanks!" in result.reply  # end node's template rendered with the collected var
    assert result.state.done
    assert result.state.outcome_tag == "completed"
    assert result.state.variables["customer_name"] == "Arjun"


@pytest.mark.asyncio
async def test_step_stays_at_node_until_collect_satisfied():
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "Sorry, what was that?", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    result = await engine.step(started.state, "mumble mumble")
    assert result.reply == "Sorry, what was that?"
    assert not result.state.done
    assert result.state.current_node == "collect"
    assert "customer_name" not in result.state.variables


@pytest.mark.asyncio
async def test_json_repair_path_when_llm_ignores_contract():
    llm = FakeLLM(responses=["Opening line.", "just a plain sentence, not json"])
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    result = await engine.step(started.state, "hello")
    assert result.reply == "just a plain sentence, not json"
    assert not result.state.done


@pytest.mark.asyncio
async def test_prose_followed_by_fenced_json_never_speaks_the_json():
    """Observed live with Claude Haiku (2026-07-12): the model prepends the
    spoken reply as prose, then attaches the whole contract object in a
    ```json fence — callers heard the raw JSON read aloud."""
    prose_plus_fence = (
        'சரி! தமிழ்ல பேசறேன்.\n\n'
        '```json\n'
        '{"reply": "சரி! தமிழ்ல பேசறேன்.", "variables": {"customer_name": "Adrik"}}\n'
        '```'
    )
    llm = FakeLLM(responses=["Opening line.", prose_plus_fence])
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    result = await engine.step(started.state, "hello")
    # collecting the variable completes this one-node flow, so the end
    # node's closing is appended — the load-bearing assertions are that the
    # spoken text starts with the model's actual reply and no JSON leaks.
    assert result.reply.startswith("சரி! தமிழ்ல பேசறேன்.")
    assert "```" not in result.reply
    assert "{" not in result.reply
    assert result.state.variables["customer_name"] == "Adrik"


@pytest.mark.asyncio
async def test_bare_json_after_prose_without_fence_parses_too():
    prose_plus_bare = (
        "Sure, noted!\n"
        '{"reply": "Got it — what days work best?", "variables": {"customer_name": "Adrik"}}'
    )
    llm = FakeLLM(responses=["Opening line.", prose_plus_bare])
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    result = await engine.step(started.state, "hello")
    assert result.reply.startswith("Got it — what days work best?")
    assert "{" not in result.reply
    assert result.state.variables["customer_name"] == "Adrik"


@pytest.mark.asyncio
async def test_turn_system_prompt_mirrors_callers_script():
    """Tamil (or Devanagari) in the caller's last message must inject an
    explicit reply-language directive — a static persona rule proved too
    weak live (models answered native-script Tamil in English, 2026-07-13)."""
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "சரி!", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    await engine.step(started.state, "அவனுக்கு அஞ்சு வயசு")
    turn_system = llm.calls[-1]["system"]
    assert "Write the reply in Tamil" in turn_system


@pytest.mark.asyncio
async def test_ambient_knowledge_grounds_conversation_turns():
    """A flow with settings.knowledge_collections searches the KB with the
    caller's own words on every conversation turn — mid-intake questions
    get grounded answers without routing through a Knowledge node."""
    flow = _simple_flow(
        settings={"persona_prompt": "You are Riya.", "knowledge_collections": ["coll-1"]}
    )
    searcher = FakeKnowledgeSearcher(results=["Group batches are Rs 2000 per month (8 classes)."])
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "It's Rs 2000 a month!", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(flow, llm, knowledge_searcher=searcher)
    started = await engine.start()

    await engine.step(started.state, "what are the monthly fees?")
    turn_system = llm.calls[-1]["system"]
    assert "BUSINESS INFORMATION" in turn_system
    assert "Rs 2000 per month" in turn_system
    assert searcher.calls[-1]["query"] == "what are the monthly fees?"
    assert searcher.calls[-1]["collections"] == ["coll-1"]


@pytest.mark.asyncio
async def test_no_ambient_knowledge_without_collections():
    llm = FakeLLM(
        responses=["Opening line.", json.dumps({"reply": "ok", "variables": {"customer_name": None}})]
    )
    searcher = FakeKnowledgeSearcher(results=["should never appear"])
    engine = Engine(_simple_flow(), llm, knowledge_searcher=searcher)
    started = await engine.start()
    await engine.step(started.state, "what are the fees?")
    assert "BUSINESS INFORMATION" not in llm.calls[-1]["system"]
    assert searcher.calls == []


@pytest.mark.asyncio
async def test_turn_prompt_lists_collected_and_missing_fields():
    """On long intakes the earliest answers slide out of the history window
    the model sees — without the ALREADY COLLECTED summary it re-asks them
    from scratch (live 2026-07-17: 7 details collected flawlessly, then
    'could I get your name please?' restarted the interview)."""
    flow = _simple_flow(
        variables=[
            {"name": "customer_name", "description": "Caller's name"},
            {"name": "age", "type": "number", "description": "Age"},
        ],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "Hi!"},
            {
                "id": "collect",
                "kind": "conversation",
                "objective": "Get name and age.",
                "collect": ["customer_name", "age"],
            },
            {"id": "end", "kind": "end", "closing": "Bye!", "outcome_tag": "done"},
        ],
    )
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "And the age?", "variables": {"customer_name": "Arjun", "age": None}}),
            json.dumps({"reply": "Got it!", "variables": {"age": 8}}),
        ]
    )
    engine = Engine(flow, llm)
    started = await engine.start()

    r1 = await engine.step(started.state, "I'm Arjun")
    assert r1.state.variables["customer_name"] == "Arjun"
    await engine.step(r1.state, "he is eight")
    turn_system = llm.calls[-1]["system"]
    assert "ALREADY COLLECTED" in turn_system
    assert '"customer_name": "Arjun"' in turn_system
    assert "STILL NEEDED" in turn_system
    assert "age" in turn_system.split("STILL NEEDED")[1]


@pytest.mark.asyncio
async def test_language_directive_ignores_single_short_blip_in_new_script():
    """A lone short Devanagari-tagged utterance mid-English-call (live
    2026-07-17: Marathi 'बरोबर आहे' flipped the agent into Hindi) must not
    produce a language directive."""
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "ok", "variables": {"customer_name": None}}),
            json.dumps({"reply": "ok", "variables": {"customer_name": None}}),
            json.dumps({"reply": "ok", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()
    r1 = await engine.step(started.state, "My name is D")
    r2 = await engine.step(r1.state, "my son's name is")
    await engine.step(r2.state, "बरोबर आहे.")
    assert "Write the reply in" not in llm.calls[-1]["system"]
    """A Tamil conversation must not flip languages because one utterance
    got transcribed in an unsupported script (observed live 2026-07-13:
    Tamil speech rendered as Gurmukhi flipped the agent into Punjabi)."""
    replies = [
        "Opening line.",
        json.dumps({"reply": "சரி!", "variables": {"customer_name": None}}),
        json.dumps({"reply": "சரி!", "variables": {"customer_name": None}}),
        json.dumps({"reply": "சரி!", "variables": {"customer_name": None}}),
    ]
    llm = FakeLLM(responses=replies)
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    r1 = await engine.step(started.state, "அவனுக்கு அஞ்சு வயசு")
    r2 = await engine.step(r1.state, "இல்ல, தெரியாது")
    # Gurmukhi garbage — no vote, Tamil majority must hold.
    await engine.step(r2.state, "ਖਣੀ ਕਲਾ ਹੈ")
    turn_system = llm.calls[-1]["system"]
    assert "Write the reply in Tamil" in turn_system


@pytest.mark.asyncio
async def test_language_directive_drops_on_clear_english_switch():
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "சரி!", "variables": {"customer_name": None}}),
            json.dumps({"reply": "Sure!", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    r1 = await engine.step(started.state, "அவனுக்கு அஞ்சு வயசு")
    await engine.step(r1.state, "can we continue in English please")
    assert "Write the reply in" not in llm.calls[-1]["system"]


@pytest.mark.asyncio
async def test_turn_system_prompt_has_no_language_directive_for_latin():
    llm = FakeLLM(
        responses=[
            "Opening line.",
            json.dumps({"reply": "Sure!", "variables": {"customer_name": None}}),
        ]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()

    await engine.step(started.state, "he is five years old")
    assert "Write the reply in" not in llm.calls[-1]["system"]


@pytest.mark.asyncio
async def test_opening_llm_failure_degrades_to_greeting_only():
    """A transient LLM failure on the opening line must never propagate —
    live, it crashed the agent job into dead air before the caller heard
    anything (2026-07-12). The greeting still plays; the conversation
    recovers on the caller's first utterance."""

    class FailingOnceLLM:
        def __init__(self):
            self.calls = 0

        async def complete(self, *, system: str, messages):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("Anthropic returned an empty completion")
            return json.dumps({"reply": "And your name?", "variables": {"customer_name": None}})

    engine = Engine(_simple_flow(), FailingOnceLLM())
    started = await engine.start()
    assert "Hi, thanks for calling!" in started.reply  # greeting survived
    assert not started.state.done
    assert any("opening failed" in t for t in started.trace)

    result = await engine.step(started.state, "hello?")
    assert result.reply == "And your name?"  # recovered on the next turn


@pytest.mark.asyncio
async def test_step_after_done_raises():
    llm = FakeLLM(
        responses=["Opening line.", json.dumps({"reply": "bye", "variables": {"customer_name": "A"}})]
    )
    engine = Engine(_simple_flow(), llm)
    started = await engine.start()
    result = await engine.step(started.state, "I'm A")
    assert result.state.done

    with pytest.raises(ValueError, match="already ended"):
        await engine.step(result.state, "are you still there?")


@pytest.mark.asyncio
async def test_decision_node_rule_branch_no_llm_call():
    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [{"name": "is_vip"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {
                    "id": "collect",
                    "kind": "conversation",
                    "objective": "ask if vip",
                    "collect": ["is_vip"],
                },
                {
                    "id": "route",
                    "kind": "decision",
                    "branches": [
                        {"when": {"var": "is_vip", "eq": True}, "to": "vip_end"},
                        {"when": "default", "to": "normal_end"},
                    ],
                },
                {"id": "vip_end", "kind": "end", "closing": "VIP bye"},
                {"id": "normal_end", "kind": "end", "closing": "normal bye"},
            ],
            "edges": [
                {"from": "start", "to": "collect"},
                {"from": "collect", "to": "route"},
            ],
        }
    )
    llm = FakeLLM(
        responses=[
            "Opening.",
            json.dumps({"reply": "got it", "variables": {"is_vip": True}}),
        ]
    )
    engine = Engine(flow, llm)
    started = await engine.start()
    result = await engine.step(started.state, "yes I'm vip")
    assert "VIP bye" in result.reply
    assert result.state.current_node == "vip_end"
    # Only 2 LLM calls total (opening + conversation turn) — the rule branch
    # matched without any LLM classification call.
    assert len(llm.calls) == 2


@pytest.mark.asyncio
async def test_decision_node_intent_branch_uses_llm_classification():
    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask what they need"},
                {
                    "id": "route",
                    "kind": "decision",
                    "branches": [
                        {"when": {"intent": "book_table"}, "to": "booking_end"},
                        {"when": "default", "to": "faq_end"},
                    ],
                },
                {"id": "booking_end", "kind": "end", "closing": "booked!"},
                {"id": "faq_end", "kind": "end", "closing": "faq handled"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "route"}],
        }
    )
    llm = FakeLLM(
        responses=[
            "Opening.",
            json.dumps({"reply": "sure thing"}),
            "book_table",  # intent classification response
        ]
    )
    engine = Engine(flow, llm)
    started = await engine.start()
    result = await engine.step(started.state, "I want to book a table for two")
    assert "booked!" in result.reply
    assert result.state.current_node == "booking_end"


@pytest.mark.asyncio
async def test_knowledge_action_and_transfer_stubs_auto_advance():
    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [{"name": "customer_name"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask", "collect": ["customer_name"]},
                {"id": "kb", "kind": "knowledge", "fallback": "act"},
                {
                    "id": "act",
                    "kind": "action",
                    "action": {"connector": "webhook", "to": "{{customer_name}}"},
                    "to": "xfer",
                },
                {"id": "xfer", "kind": "transfer", "number": "+911234567890", "to": "end"},
                {"id": "end", "kind": "end", "closing": "done"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "kb"}],
        }
    )
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"customer_name": "Arjun"}})])
    engine = Engine(flow, llm)
    started = await engine.start()
    result = await engine.step(started.state, "anything")
    assert "I'll transfer you to +911234567890 now." in result.reply
    assert "done" in result.reply
    assert result.state.done
    assert "knowledge:kb (stub" in "".join(result.trace)
    action_trace = next(t for t in result.trace if t.startswith("action:act"))
    assert "(dry-run)" in action_trace
    # The action payload is rendered with variables collected earlier in the
    # same turn — proves dry-run rendering isn't just echoing the template.
    assert "Arjun" in action_trace
    assert "transfer:xfer (stub" in "".join(result.trace)


@pytest.mark.asyncio
async def test_persona_prompt_template_is_rendered_before_reaching_the_llm():
    flow = _simple_flow(settings={"persona_prompt": "You work at {{tenant_name}}."})
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "hi", "variables": {"customer_name": "A"}})])
    engine = Engine(flow, llm, tenant_name="Demo Clinic")
    started = await engine.start()
    await engine.step(started.state, "hi")

    systems = [call["system"] for call in llm.calls]
    assert all("Demo Clinic" in s for s in systems)
    assert all("{{tenant_name}}" not in s for s in systems)


def test_engine_state_round_trips_through_dict():
    from intelzo_flow_engine import EngineState

    state = EngineState(current_node="collect", variables={"a": 1}, history=[{"role": "user", "content": "hi"}])
    restored = EngineState.from_dict(state.to_dict())
    assert restored == state


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


def test_render_template_joins_list_values_naturally():
    rendered = render_template("See you {{preferred_days}}!", {"preferred_days": ["sat", "sun"]})
    assert rendered == "See you sat, sun!"


def _lookup_flow(**overrides) -> WorkflowFlowConfig:
    base = dict(
        settings={"persona_prompt": "You are a resort booking assistant."},
        variables=[
            {"name": "preferred_date", "description": "date"},
            {"name": "party_size", "type": "number"},
            {"name": "room_available", "type": "boolean"},
        ],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "Hi!"},
            {
                "id": "check",
                "kind": "lookup",
                "connector_id": "conn_pms",
                "request_template": {"date": "{{preferred_date}}"},
                "response_mapping": {"available": "room_available"},
                "to": "yes_end",
                "on_error": "error_end",
            },
            {"id": "yes_end", "kind": "end", "closing": "Available: {{room_available}}"},
            {"id": "error_end", "kind": "end", "closing": "Sorry, couldn't check right now."},
        ],
        edges=[{"from": "start", "to": "check"}],
    )
    base.update(overrides)
    return WorkflowFlowConfig.model_validate(base)


@pytest.mark.asyncio
async def test_lookup_node_success_maps_response_into_variables():
    executor = FakeLookupExecutor(response={"available": True})
    engine = Engine(_lookup_flow(), FakeLLM(), lookup_executor=executor)
    result = await engine.start()
    assert result.state.current_node == "yes_end"
    assert result.state.variables["room_available"] is True
    assert "Available: True" in result.reply
    assert executor.calls[0]["connector_id"] == "conn_pms"


@pytest.mark.asyncio
async def test_lookup_node_error_takes_on_error_path():
    executor = FakeLookupExecutor(error=TimeoutError("upstream too slow"))
    engine = Engine(_lookup_flow(), FakeLLM(), lookup_executor=executor)
    result = await engine.start()
    assert result.state.current_node == "error_end"
    assert "couldn't check" in result.reply
    assert any("failed" in t for t in result.trace)


@pytest.mark.asyncio
async def test_lookup_node_without_executor_is_a_stub_taking_on_error():
    engine = Engine(_lookup_flow(), FakeLLM())
    result = await engine.start()
    assert result.state.current_node == "error_end"
    assert any("stub" in t for t in result.trace)


def _knowledge_flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "You are a helpful assistant."},
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask"},
                {"id": "kb", "kind": "knowledge", "collections": ["faq"], "fallback": "collect"},
                {"id": "end", "kind": "end", "closing": "bye"},
            ],
            "edges": [{"from": "start", "to": "collect"}],
        }
    )


@pytest.mark.asyncio
async def test_knowledge_node_with_searcher_folds_snippets_into_system_prompt():
    searcher = FakeKnowledgeSearcher(results=["Opening hours are 9am-6pm."])
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "We're open 9-6"})])
    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "nodes": [
                {"id": "kb", "kind": "knowledge", "collections": ["faq"], "fallback": "faq_collect"},
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "faq_collect", "kind": "conversation", "objective": "answer FAQ"},
                {"id": "end", "kind": "end", "closing": "bye"},
            ],
            "edges": [{"from": "start", "to": "kb"}],
        }
    )
    engine = Engine(flow, llm, knowledge_searcher=searcher)
    result = await engine.start()
    assert result.state.current_node == "faq_collect"
    assert result.state.variables["_knowledge_found"] is True
    opening_system = llm.calls[0]["system"]
    assert "Opening hours are 9am-6pm." in opening_system
    assert any("found 1 snippet" in t for t in result.trace)


@pytest.mark.asyncio
async def test_knowledge_node_no_match_still_advances_without_context():
    searcher = FakeKnowledgeSearcher(results=[])
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "not sure"})])
    flow = WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "kb", "kind": "knowledge", "collections": ["faq"], "fallback": "faq_collect"},
                {"id": "faq_collect", "kind": "conversation", "objective": "answer FAQ"},
                {"id": "end", "kind": "end", "closing": "bye"},
            ],
            "edges": [{"from": "start", "to": "kb"}],
        }
    )
    engine = Engine(flow, llm, knowledge_searcher=searcher)
    result = await engine.start()
    assert result.state.variables["_knowledge_found"] is False
    opening_system = llm.calls[0]["system"]
    assert "Relevant information" not in opening_system


def _typed_collect_flow(var: dict) -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [var],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask", "collect": [var["name"]]},
                {"id": "end", "kind": "end", "closing": "bye {{" + var["name"] + "}}"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
        }
    )


@pytest.mark.asyncio
async def test_select_variable_rejects_off_list_value_and_reasks():
    var = {"name": "skill_level", "type": "select", "options": ["beginner", "intermediate", "advanced"]}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "hmm", "variables": {"skill_level": "expert"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "I'm an expert")
    assert not result.state.done
    assert "skill_level" not in result.state.variables


@pytest.mark.asyncio
async def test_select_variable_accepts_case_insensitive_match():
    var = {"name": "skill_level", "type": "select", "options": ["beginner", "intermediate", "advanced"]}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "got it", "variables": {"skill_level": "Beginner"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "beginner")
    assert result.state.done
    assert result.state.variables["skill_level"] == "beginner"


@pytest.mark.asyncio
async def test_multiselect_variable_filters_to_valid_subset():
    var = {"name": "preferred_days", "type": "multiselect", "options": ["sat", "sun"]}
    llm = FakeLLM(
        responses=["Opening.", json.dumps({"reply": "ok", "variables": {"preferred_days": ["sat", "sun", "mon"]}})]
    )
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "saturdays and sundays and mondays")
    assert result.state.variables["preferred_days"] == ["sat", "sun"]
    assert result.state.done


@pytest.mark.asyncio
async def test_number_variable_coerces_and_rejects_invalid():
    var = {"name": "party_size", "type": "number"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"party_size": "not a number"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "a lot of people")
    assert not result.state.done
    assert "party_size" not in result.state.variables


def _action_flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [{"name": "customer_name"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask", "collect": ["customer_name"]},
                {
                    "id": "notify",
                    "kind": "action",
                    "action": {"connector_id": "conn_sms", "to": "{{customer_name}}", "message": "booked!"},
                    "to": "end",
                },
                {"id": "end", "kind": "end", "closing": "bye"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "notify"}],
        }
    )


@pytest.mark.asyncio
async def test_action_node_without_dispatcher_stays_dry_run():
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"customer_name": "Arjun"}})])
    engine = Engine(_action_flow(), llm)
    started = await engine.start()
    result = await engine.step(started.state, "I'm Arjun")
    assert any("(dry-run)" in t for t in result.trace)
    assert result.state.done


@pytest.mark.asyncio
async def test_action_node_with_dispatcher_fires_for_real():
    dispatcher = FakeActionDispatcher()
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"customer_name": "Arjun"}})])
    engine = Engine(_action_flow(), llm, action_dispatcher=dispatcher)
    started = await engine.start()
    result = await engine.step(started.state, "I'm Arjun")
    assert len(dispatcher.calls) == 1
    assert dispatcher.calls[0]["connector_id"] == "conn_sms"
    assert dispatcher.calls[0]["payload"]["to"] == "Arjun"  # templated before dispatch
    assert result.state.done  # always continues to `to`, dispatch outcome doesn't gate it


@pytest.mark.asyncio
async def test_action_node_dispatch_failure_does_not_block_flow():
    dispatcher = FakeActionDispatcher(error=RuntimeError("connector down"))
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"customer_name": "Arjun"}})])
    engine = Engine(_action_flow(), llm, action_dispatcher=dispatcher)
    started = await engine.start()
    result = await engine.step(started.state, "I'm Arjun")
    assert result.state.done
    assert any("dispatch failed" in t for t in result.trace)


@pytest.mark.asyncio
async def test_boolean_variable_coerces_yes_string():
    var = {"name": "played_before", "type": "boolean"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "great", "variables": {"played_before": "yes"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "yes I have")
    assert result.state.done
    assert result.state.variables["played_before"] is True


# -- Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md) ------


@pytest.mark.asyncio
async def test_date_variable_normalizes_iso_and_rejects_non_iso():
    var = {"name": "checkin_date", "type": "date"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"checkin_date": "next Monday"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "next Monday")
    assert not result.state.done
    assert "checkin_date" not in result.state.variables


@pytest.mark.asyncio
async def test_date_variable_accepts_iso_date():
    var = {"name": "checkin_date", "type": "date"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"checkin_date": "2026-08-20"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "August 20th 2026")
    assert result.state.done
    assert result.state.variables["checkin_date"] == "2026-08-20"


@pytest.mark.asyncio
async def test_date_variable_rejects_past_date_when_not_allowed():
    var = {"name": "checkin_date", "type": "date", "allow_past": False}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"checkin_date": "2020-01-01"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "January 1st 2020")
    assert not result.state.done
    assert "checkin_date" not in result.state.variables


@pytest.mark.asyncio
async def test_time_variable_normalizes_hh_mm():
    var = {"name": "checkin_time", "type": "time"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"checkin_time": "9:05"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "five past nine")
    assert result.state.done
    assert result.state.variables["checkin_time"] == "09:05"


@pytest.mark.asyncio
async def test_datetime_variable_normalizes_and_validates():
    var = {"name": "appointment", "type": "datetime"}
    llm = FakeLLM(
        responses=["Opening.", json.dumps({"reply": "ok", "variables": {"appointment": "2026-08-20T14:30:00"}})]
    )
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "August 20th at 2:30pm")
    assert result.state.done
    assert result.state.variables["appointment"] == "2026-08-20T14:30"


@pytest.mark.asyncio
async def test_email_variable_normalizes_case_and_rejects_invalid():
    var = {"name": "email", "type": "email"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"email": "Arjun@Example.COM"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "arjun at example dot com")
    assert result.state.done
    assert result.state.variables["email"] == "arjun@example.com"


@pytest.mark.asyncio
async def test_email_variable_rejects_malformed_address():
    var = {"name": "email", "type": "email"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"email": "not-an-email"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "not an email")
    assert not result.state.done
    assert "email" not in result.state.variables


@pytest.mark.asyncio
async def test_phone_variable_normalizes_to_e164_indian_default():
    var = {"name": "phone", "type": "phone"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "ok", "variables": {"phone": "9876543210"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "9876543210")
    assert result.state.done
    assert result.state.variables["phone"] == "+919876543210"


@pytest.mark.asyncio
async def test_phone_variable_rejects_invalid_number():
    var = {"name": "phone", "type": "phone"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"phone": "123"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "one two three")
    assert not result.state.done
    assert "phone" not in result.state.variables


@pytest.mark.asyncio
async def test_number_variable_enforces_min_max_range():
    var = {"name": "party_size", "type": "number", "min": 1, "max": 12}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"party_size": "50"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "fifty people")
    assert not result.state.done
    assert "party_size" not in result.state.variables


@pytest.mark.asyncio
async def test_string_variable_enforces_pattern():
    var = {"name": "pin_code", "type": "string", "pattern": r"\d{6}"}
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "?", "variables": {"pin_code": "abc"}})])
    engine = Engine(_typed_collect_flow(var), llm)
    started = await engine.start()
    result = await engine.step(started.state, "abc")
    assert not result.state.done
    assert "pin_code" not in result.state.variables


def _confirm_flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "x"},
            "variables": [{"name": "email", "type": "email", "confirm": True}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "collect", "kind": "conversation", "objective": "ask for email", "collect": ["email"]},
                {"id": "end", "kind": "end", "closing": "bye {{email}}"},
            ],
            "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
        }
    )


@pytest.mark.asyncio
async def test_confirm_field_asks_readback_question_before_advancing():
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "got it", "variables": {"email": "a@b.com"}})])
    engine = Engine(_confirm_flow(), llm)
    started = await engine.start()
    result = await engine.step(started.state, "a at b dot com")
    assert not result.state.done
    assert result.state.pending_confirmation == "email"
    assert "a@b.com" in result.reply
    assert "confirm" in result.reply.lower()


@pytest.mark.asyncio
async def test_confirm_field_accepted_on_yes_then_advances():
    llm = FakeLLM(responses=["Opening.", json.dumps({"reply": "got it", "variables": {"email": "a@b.com"}})])
    engine = Engine(_confirm_flow(), llm)
    started = await engine.start()
    mid = await engine.step(started.state, "a at b dot com")
    result = await engine.step(mid.state, "yes")
    assert result.state.done
    assert result.state.variables["email"] == "a@b.com"
    assert result.state.confirmed == ["email"]
    assert result.state.pending_confirmation is None


@pytest.mark.asyncio
async def test_confirm_field_rejected_on_no_clears_value_and_reasks():
    llm = FakeLLM(
        responses=[
            "Opening.",
            json.dumps({"reply": "got it", "variables": {"email": "a@b.com"}}),
            json.dumps({"reply": "no problem, what's your email?"}),
        ]
    )
    engine = Engine(_confirm_flow(), llm)
    started = await engine.start()
    mid = await engine.step(started.state, "a at b dot com")
    result = await engine.step(mid.state, "no that's wrong")
    assert not result.state.done
    assert result.state.variables.get("email") is None
    assert result.state.confirmed == []
    assert result.state.pending_confirmation is None


@pytest.mark.asyncio
async def test_confirm_uses_llm_classification_for_ambiguous_reply():
    llm = FakeLLM(
        responses=[
            "Opening.",
            json.dumps({"reply": "got it", "variables": {"email": "a@b.com"}}),
            "yes",  # LLM yes/no classification for an ambiguous confirmation reply
        ]
    )
    engine = Engine(_confirm_flow(), llm)
    started = await engine.start()
    mid = await engine.step(started.state, "a at b dot com")
    result = await engine.step(mid.state, "that's exactly right, thank you")
    assert result.state.done
    assert result.state.confirmed == ["email"]


def _nested_lookup_flow() -> WorkflowFlowConfig:
    return WorkflowFlowConfig.model_validate(
        {
            "settings": {"persona_prompt": "You are a resort booking assistant."},
            "variables": [{"name": "preferred_date"}, {"name": "price", "type": "number"}],
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "Hi!"},
                {
                    "id": "check",
                    "kind": "lookup",
                    "connector_id": "conn_pms",
                    "operation": "check_availability",
                    "request_template": {"date": "{{preferred_date}}"},
                    "response_mapping": {"data.rooms[0].price": "price"},
                    "to": "yes_end",
                    "on_error": "error_end",
                },
                {"id": "yes_end", "kind": "end", "closing": "Price: {{price}}"},
                {"id": "error_end", "kind": "end", "closing": "Sorry, couldn't check right now."},
            ],
            "edges": [{"from": "start", "to": "check"}],
        }
    )


@pytest.mark.asyncio
async def test_lookup_node_passes_operation_and_resolves_nested_response_path():
    executor = FakeLookupExecutor(response={"data": {"rooms": [{"price": 4200}]}})
    engine = Engine(_nested_lookup_flow(), FakeLLM(), lookup_executor=executor)
    result = await engine.start()
    assert result.state.current_node == "yes_end"
    assert result.state.variables["price"] == 4200
    assert "Price: 4200" in result.reply
    assert executor.calls[0]["operation"] == "check_availability"


@pytest.mark.asyncio
async def test_lookup_node_nested_path_not_found_leaves_variable_unset():
    executor = FakeLookupExecutor(response={"data": {"rooms": []}})
    engine = Engine(_nested_lookup_flow(), FakeLLM(), lookup_executor=executor)
    result = await engine.start()
    assert result.state.current_node == "yes_end"
    assert "price" not in result.state.variables

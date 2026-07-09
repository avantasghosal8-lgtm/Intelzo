import pytest
from pydantic import ValidationError

from intelzo_schemas import (
    FlowVariable,
    LookupNode,
    ProviderConfig,
    PromptFlowConfig,
    RuntimeConfig,
    WorkflowFlowConfig,
)


def test_round_trips_the_phase1_doc_example_shape():
    cfg = RuntimeConfig(
        tenant_id="t_demo",
        endpoint_id="web_default",
        language="hi-IN",
        stt=ProviderConfig(provider="sarvam", params={"model": "saarika:v2.5"}),
        llm=ProviderConfig(provider="sarvam", params={"model": "sarvam-30b", "temperature": 0.4}),
        tts=ProviderConfig(provider="sarvam", params={"model": "bulbul:v2", "speaker": "anushka"}),
        flow=PromptFlowConfig(system_prompt="You are a receptionist.", greeting="Hi!"),
    )
    assert cfg.tts.params["speaker"] == "anushka"
    assert cfg.flow.type == "prompt"


def test_rejects_unknown_top_level_fields():
    with pytest.raises(ValidationError):
        RuntimeConfig.model_validate(
            {
                "tenant_id": "t_demo",
                "endpoint_id": "web_default",
                "language": "hi-IN",
                "stt": {"provider": "sarvam", "params": {}},
                "llm": {"provider": "sarvam", "params": {}},
                "tts": {"provider": "sarvam", "params": {}},
                "flow": {"type": "prompt", "system_prompt": "x", "greeting": "y"},
                "unexpected_field": "boom",
            }
        )


def test_flow_discriminates_on_type_dict_input():
    cfg = RuntimeConfig.model_validate(
        {
            "tenant_id": "t_demo",
            "endpoint_id": "web_default",
            "language": "hi-IN",
            "stt": {"provider": "sarvam", "params": {}},
            "llm": {"provider": "sarvam", "params": {}},
            "tts": {"provider": "sarvam", "params": {}},
            "flow": {"type": "prompt", "system_prompt": "x", "greeting": "y"},
        }
    )
    assert isinstance(cfg.flow, PromptFlowConfig)


def test_workflow_flow_config_round_trips():
    workflow = WorkflowFlowConfig(
        settings={"persona_prompt": "You are Riya, a receptionist."},
        variables=[{"name": "customer_name", "description": "Caller's name"}],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "Hi {{customer_name}}!"},
            {
                "id": "collect",
                "kind": "conversation",
                "objective": "Get the caller's name.",
                "collect": ["customer_name"],
            },
            {"id": "end", "kind": "end", "closing": "Bye {{customer_name}}!"},
        ],
        edges=[{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
    )
    cfg = RuntimeConfig(
        tenant_id="t_demo",
        endpoint_id="web_default",
        language="hi-IN",
        stt=ProviderConfig(provider="sarvam", params={}),
        llm=ProviderConfig(provider="sarvam", params={}),
        tts=ProviderConfig(provider="sarvam", params={}),
        flow=workflow,
    )
    assert cfg.flow.type == "workflow"
    assert cfg.flow.start_node().id == "start"
    assert cfg.flow.node("collect").objective == "Get the caller's name."


def test_workflow_flow_config_rejects_extra_fields():
    with pytest.raises(ValidationError):
        WorkflowFlowConfig.model_validate(
            {
                "settings": {"persona_prompt": "x"},
                "nodes": [{"id": "s", "kind": "start", "greeting": "hi", "not_a_field": 1}],
                "edges": [],
            }
        )


def test_runtime_config_dispatches_workflow_flow_from_raw_dict():
    # This is the exact shape Backend/api's runtime-config resolver passes
    # in from a CallFlow row's flow_json JSONB column (a plain dict, not a
    # pre-constructed model) — the discriminated union must parse it without
    # any manual dispatch code on the caller's side.
    cfg = RuntimeConfig(
        tenant_id="t_demo",
        endpoint_id="web_default",
        language="hi-IN",
        stt={"provider": "sarvam", "params": {}},
        llm={"provider": "sarvam", "params": {}},
        tts={"provider": "sarvam", "params": {}},
        flow={
            "type": "workflow",
            "settings": {"persona_prompt": "x"},
            "nodes": [
                {"id": "start", "kind": "start", "greeting": "hi"},
                {"id": "end", "kind": "end", "closing": "bye"},
            ],
            "edges": [{"from": "start", "to": "end"}],
        },
    )
    assert isinstance(cfg.flow, WorkflowFlowConfig)


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


def test_flow_variable_defaults_to_string_type_backward_compatible():
    var = FlowVariable(name="customer_name", description="Caller's name")
    assert var.type == "string"
    assert var.options == []
    assert var.label == ""


def test_flow_variable_accepts_select_and_multiselect_with_options():
    select_var = FlowVariable(name="skill_level", type="select", options=["beginner", "intermediate", "advanced"])
    multi_var = FlowVariable(name="preferred_days", type="multiselect", options=["mon", "tue", "wed"])
    assert select_var.type == "select"
    assert multi_var.options == ["mon", "tue", "wed"]


def test_workflow_flow_config_round_trips_lookup_node():
    workflow = WorkflowFlowConfig(
        settings={"persona_prompt": "You are a resort booking assistant."},
        variables=[
            {"name": "preferred_date", "description": "Requested date"},
            {"name": "party_size", "type": "number"},
            {"name": "room_available", "type": "boolean"},
        ],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "Hi!"},
            {
                "id": "check_availability",
                "kind": "lookup",
                "connector_id": "conn_pms",
                "request_template": {"date": "{{preferred_date}}", "adults": "{{party_size}}"},
                "response_mapping": {"available": "room_available"},
                "to": "end",
                "on_error": "end",
            },
            {"id": "end", "kind": "end", "closing": "Bye!"},
        ],
        edges=[{"from": "start", "to": "check_availability"}],
    )
    lookup = workflow.node("check_availability")
    assert isinstance(lookup, LookupNode)
    assert lookup.connector_id == "conn_pms"
    assert lookup.on_error == "end"
    assert lookup.timeout_seconds == 3.0


# -- Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md) --


def test_flow_variable_accepts_new_typed_fields_backward_compatible():
    var = FlowVariable(name="checkin_date", type="date")
    assert var.confirm is False
    assert var.min is None
    assert var.max is None
    assert var.pattern == ""
    assert var.allow_past is True
    assert var.allow_future is True


@pytest.mark.parametrize("vtype", ["date", "time", "datetime", "email", "phone"])
def test_flow_variable_accepts_each_new_type(vtype):
    var = FlowVariable(name="f", type=vtype, confirm=True, allow_past=False)
    assert var.type == vtype
    assert var.confirm is True
    assert var.allow_past is False


def test_lookup_node_operation_defaults_to_default_backward_compatible():
    workflow = WorkflowFlowConfig(
        settings={"persona_prompt": "x"},
        nodes=[
            {"id": "start", "kind": "start", "greeting": "hi"},
            {
                "id": "lookup",
                "kind": "lookup",
                "connector_id": "c1",
                "to": "end",
                "on_error": "end",
            },
            {"id": "end", "kind": "end", "closing": "bye"},
        ],
        edges=[{"from": "start", "to": "lookup"}],
    )
    lookup = workflow.node("lookup")
    assert isinstance(lookup, LookupNode)
    assert lookup.operation == "default"


def test_lookup_node_accepts_explicit_operation_and_nested_response_mapping_path():
    workflow = WorkflowFlowConfig(
        settings={"persona_prompt": "x"},
        variables=[{"name": "price", "type": "number"}],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "hi"},
            {
                "id": "lookup",
                "kind": "lookup",
                "connector_id": "c1",
                "operation": "check_availability",
                "response_mapping": {"data.rooms[0].price": "price"},
                "to": "end",
                "on_error": "end",
            },
            {"id": "end", "kind": "end", "closing": "bye"},
        ],
        edges=[{"from": "start", "to": "lookup"}],
    )
    lookup = workflow.node("lookup")
    assert isinstance(lookup, LookupNode)
    assert lookup.operation == "check_availability"
    assert lookup.response_mapping == {"data.rooms[0].price": "price"}


def test_lookup_node_requires_on_error_field():
    with pytest.raises(ValidationError):
        WorkflowFlowConfig.model_validate(
            {
                "settings": {"persona_prompt": "x"},
                "nodes": [
                    {"id": "start", "kind": "start", "greeting": "hi"},
                    {
                        "id": "lookup",
                        "kind": "lookup",
                        "connector_id": "c1",
                        "to": "end",
                        # on_error omitted — required field
                    },
                    {"id": "end", "kind": "end", "closing": "bye"},
                ],
                "edges": [{"from": "start", "to": "lookup"}],
            }
        )

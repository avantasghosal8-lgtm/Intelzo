from __future__ import annotations

from intelzo_schemas import WorkflowFlowConfig
from intelzo_flow_engine import validate_workflow


def _codes(flow: WorkflowFlowConfig) -> set[str]:
    return {issue.code for issue in validate_workflow(flow)}


def _valid_flow(**overrides) -> dict:
    base = dict(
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
    base.update(overrides)
    return base


def test_valid_flow_has_no_issues():
    flow = WorkflowFlowConfig.model_validate(_valid_flow())
    assert validate_workflow(flow) == []


def test_missing_start_node():
    flow = WorkflowFlowConfig.model_validate(
        _valid_flow(nodes=[n for n in _valid_flow()["nodes"] if n["kind"] != "start"], edges=[{"from": "collect", "to": "end"}])
    )
    assert "missing_start" in _codes(flow)


def test_multiple_start_nodes():
    nodes = _valid_flow()["nodes"] + [{"id": "start2", "kind": "start", "greeting": "hi"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes))
    assert "multiple_start" in _codes(flow)


def test_missing_end_node():
    nodes = [n for n in _valid_flow()["nodes"] if n["kind"] != "end"]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes, edges=[{"from": "start", "to": "collect"}]))
    assert "missing_end" in _codes(flow)


def test_edge_unknown_target():
    flow = WorkflowFlowConfig.model_validate(
        _valid_flow(edges=[{"from": "start", "to": "collect"}, {"from": "collect", "to": "nonexistent"}])
    )
    codes = _codes(flow)
    assert "edge_unknown_target" in codes


def test_unreachable_node():
    nodes = _valid_flow()["nodes"] + [{"id": "orphan", "kind": "end", "closing": "never reached"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes))
    assert "unreachable_node" in _codes(flow)


def test_dead_end_non_end_node():
    # "collect" node points nowhere (no outgoing edge) and isn't an end node.
    flow = WorkflowFlowConfig.model_validate(_valid_flow(edges=[{"from": "start", "to": "collect"}]))
    codes = _codes(flow)
    assert "dead_end" in codes
    assert "wrong_outgoing_edge_count" in codes  # collect now has 0 outgoing edges, needs exactly 1


def test_decision_missing_default_branch():
    nodes = [
        {"id": "start", "kind": "start", "greeting": "hi"},
        {"id": "route", "kind": "decision", "branches": [{"when": {"var": "x", "eq": True}, "to": "end"}]},
        {"id": "end", "kind": "end", "closing": "bye"},
    ]
    edges = [{"from": "start", "to": "route"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes, edges=edges, variables=[]))
    assert "decision_missing_default" in _codes(flow)


def test_decision_multiple_default_branches():
    nodes = [
        {"id": "start", "kind": "start", "greeting": "hi"},
        {
            "id": "route",
            "kind": "decision",
            "branches": [{"when": "default", "to": "end"}, {"when": "default", "to": "end"}],
        },
        {"id": "end", "kind": "end", "closing": "bye"},
    ]
    edges = [{"from": "start", "to": "route"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes, edges=edges, variables=[]))
    assert "decision_multiple_default" in _codes(flow)


def test_undeclared_variable_in_template():
    flow = WorkflowFlowConfig.model_validate(_valid_flow(variables=[]))
    codes = _codes(flow)
    assert "undeclared_variable" in codes
    assert "undeclared_collect_variable" in codes


def test_empty_objective():
    nodes = _valid_flow()["nodes"]
    nodes[1]["objective"] = "   "
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes))
    assert "empty_objective" in _codes(flow)


def test_wrong_outgoing_edge_count_too_many():
    nodes = _valid_flow()["nodes"] + [{"id": "end2", "kind": "end", "closing": "also bye"}]
    edges = [
        {"from": "start", "to": "collect"},
        {"from": "collect", "to": "end"},
        {"from": "collect", "to": "end2"},
    ]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes, edges=edges))
    assert "wrong_outgoing_edge_count" in _codes(flow)


def test_duplicate_node_id():
    nodes = _valid_flow()["nodes"] + [{"id": "start", "kind": "end", "closing": "dup"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes))
    assert "duplicate_node_id" in _codes(flow)


def test_undeclared_variable_in_persona_prompt():
    flow = WorkflowFlowConfig.model_validate(
        _valid_flow(settings={"persona_prompt": "You work at {{clinic_nickname}}."})
    )
    assert "undeclared_variable" in _codes(flow)


def test_builtin_template_vars_do_not_need_declaring():
    nodes = [
        {"id": "start", "kind": "start", "greeting": "Hi, thanks for calling {{tenant_name}}!"},
        {"id": "chat", "kind": "conversation", "objective": "Chat with {{caller_number}}."},
        {"id": "end", "kind": "end", "closing": "Bye, it's {{now}}."},
    ]
    edges = [{"from": "start", "to": "chat"}, {"from": "chat", "to": "end"}]
    flow = WorkflowFlowConfig.model_validate(_valid_flow(nodes=nodes, edges=edges, variables=[]))
    codes = _codes(flow)
    assert "undeclared_variable" not in codes


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md) --


def _lookup_flow(**overrides) -> dict:
    base = dict(
        settings={"persona_prompt": "x"},
        variables=[{"name": "preferred_date"}, {"name": "room_available", "type": "boolean"}],
        nodes=[
            {"id": "start", "kind": "start", "greeting": "hi"},
            {
                "id": "check",
                "kind": "lookup",
                "connector_id": "conn_pms",
                "request_template": {"date": "{{preferred_date}}"},
                "response_mapping": {"available": "room_available"},
                "to": "end",
                "on_error": "end",
            },
            {"id": "end", "kind": "end", "closing": "bye {{room_available}}"},
        ],
        edges=[{"from": "start", "to": "check"}],
    )
    base.update(overrides)
    return base


def test_valid_lookup_flow_has_no_issues():
    flow = WorkflowFlowConfig.model_validate(_lookup_flow())
    assert validate_workflow(flow) == []


def test_lookup_node_missing_connector():
    nodes = _lookup_flow()["nodes"]
    nodes[1]["connector_id"] = "  "
    flow = WorkflowFlowConfig.model_validate(_lookup_flow(nodes=nodes))
    assert "missing_connector" in _codes(flow)


def test_lookup_node_unknown_on_error_target():
    nodes = _lookup_flow()["nodes"]
    nodes[1]["on_error"] = "does_not_exist"
    flow = WorkflowFlowConfig.model_validate(_lookup_flow(nodes=nodes))
    assert "node_unknown_target" in _codes(flow)


def test_lookup_node_response_mapping_to_undeclared_variable():
    flow = WorkflowFlowConfig.model_validate(_lookup_flow(variables=[{"name": "preferred_date"}]))
    assert "undeclared_response_mapping_variable" in _codes(flow)


def test_lookup_node_undeclared_variable_in_request_template():
    nodes = _lookup_flow()["nodes"]
    nodes[1]["request_template"] = {"date": "{{nope}}"}
    flow = WorkflowFlowConfig.model_validate(_lookup_flow(nodes=nodes))
    assert "undeclared_variable" in _codes(flow)


def test_choice_variable_missing_options():
    flow = WorkflowFlowConfig.model_validate(_valid_flow(variables=[{"name": "customer_name", "type": "select"}]))
    assert "choice_variable_missing_options" in _codes(flow)


def test_scalar_variable_with_options_is_flagged():
    flow = WorkflowFlowConfig.model_validate(
        _valid_flow(variables=[{"name": "customer_name", "options": ["a", "b"]}])
    )
    assert "scalar_variable_has_options" in _codes(flow)


def test_select_variable_with_options_is_valid():
    flow = WorkflowFlowConfig.model_validate(
        _valid_flow(variables=[{"name": "customer_name", "type": "select", "options": ["a", "b"]}])
    )
    assert "choice_variable_missing_options" not in _codes(flow)
    assert "scalar_variable_has_options" not in _codes(flow)

"""Static structural validation for `WorkflowFlowConfig` graphs.

Used two ways: as live editor feedback (`POST /call-flows/validate` in
Backend/api, called on debounce while a tenant edits a flow in the Studio
canvas) and as the publish gate (a flow with any issue here cannot be
published — see document/Phases/phase-3.2-flow-studio.md §4's "Validation
rail"). Pure structural checks; no LLM/network calls, so this is cheap
enough to run on every keystroke-debounce.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from intelzo_schemas import (
    ActionNode,
    ConversationNode,
    DecisionNode,
    EndNode,
    KnowledgeNode,
    LookupNode,
    StartNode,
    TransferNode,
    WorkflowFlowConfig,
    WorkflowNode,
)

_CHOICE_VARIABLE_TYPES = {"select", "multiselect"}

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_BUILTIN_TEMPLATE_VARS = {"tenant_name", "caller_number", "now"}


@dataclass
class ValidationIssue:
    code: str
    message: str
    node_id: str | None = None


def _node_internal_targets(node: WorkflowNode) -> list[str]:
    """Targets a node points at directly (not via a top-level `edges` row).
    `start` and `conversation` nodes only ever move on via `edges`."""
    if isinstance(node, DecisionNode):
        return [b.to for b in node.branches]
    if isinstance(node, KnowledgeNode):
        return [node.fallback]
    if isinstance(node, ActionNode):
        return [node.to]
    if isinstance(node, LookupNode):
        return [node.to, node.on_error]
    if isinstance(node, TransferNode):
        return [node.to]
    return []


def _check_template(
    text: str, node_id: str | None, declared_vars: set[str], issues: list[ValidationIssue]
) -> None:
    for match in _TEMPLATE_RE.findall(text):
        if match not in declared_vars and match not in _BUILTIN_TEMPLATE_VARS:
            issues.append(
                ValidationIssue(
                    "undeclared_variable",
                    f"{{{{{match}}}}} is used but not declared as a variable.",
                    node_id,
                )
            )


def _check_template_deep(
    obj: object, node_id: str | None, declared_vars: set[str], issues: list[ValidationIssue]
) -> None:
    """Same check as `_check_template`, walked recursively — a Lookup node's
    `request_template` is a nested dict/list of strings, not one string."""
    if isinstance(obj, str):
        _check_template(obj, node_id, declared_vars, issues)
    elif isinstance(obj, dict):
        for v in obj.values():
            _check_template_deep(v, node_id, declared_vars, issues)
    elif isinstance(obj, list):
        for v in obj:
            _check_template_deep(v, node_id, declared_vars, issues)


def validate_workflow(flow: WorkflowFlowConfig) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    node_ids = {n.id for n in flow.nodes}
    declared_vars = {v.name for v in flow.variables}

    seen_ids: set[str] = set()
    for n in flow.nodes:
        if n.id in seen_ids:
            issues.append(ValidationIssue("duplicate_node_id", f"Node id '{n.id}' is used more than once.", n.id))
        seen_ids.add(n.id)

    # Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    # §6a): options are meaningful only for the two choice types — enforced
    # here (a clear validation message) rather than in the schema itself.
    for v in flow.variables:
        if v.type in _CHOICE_VARIABLE_TYPES and not v.options:
            issues.append(
                ValidationIssue(
                    "choice_variable_missing_options",
                    f"Variable '{v.name}' is type '{v.type}' but declares no options.",
                )
            )
        elif v.type not in _CHOICE_VARIABLE_TYPES and v.options:
            issues.append(
                ValidationIssue(
                    "scalar_variable_has_options",
                    f"Variable '{v.name}' is type '{v.type}' and shouldn't declare options.",
                )
            )
        # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md
        # §5b): catch a variable definition that could never collect
        # anything (an impossible min/max range) or a `pattern` that isn't
        # even a valid regex, at author time rather than as a silent
        # always-null field a caller would hit live.
        if v.type == "number" and v.min is not None and v.max is not None and v.min > v.max:
            issues.append(
                ValidationIssue(
                    "impossible_number_range",
                    f"Variable '{v.name}' has min ({v.min}) greater than max ({v.max}).",
                )
            )
        if v.type == "string" and v.pattern:
            try:
                re.compile(v.pattern)
            except re.error as exc:
                issues.append(
                    ValidationIssue("invalid_pattern", f"Variable '{v.name}' has an invalid regex pattern: {exc}.")
                )
        elif v.type != "string" and v.pattern:
            issues.append(
                ValidationIssue(
                    "pattern_on_non_string_variable",
                    f"Variable '{v.name}' is type '{v.type}' and shouldn't declare a pattern.",
                )
            )

    starts = [n for n in flow.nodes if isinstance(n, StartNode)]
    if len(starts) == 0:
        issues.append(ValidationIssue("missing_start", "The flow has no start node."))
    elif len(starts) > 1:
        issues.append(ValidationIssue("multiple_start", "The flow has more than one start node."))

    if not any(isinstance(n, EndNode) for n in flow.nodes):
        issues.append(ValidationIssue("missing_end", "The flow has no end node."))

    for e in flow.edges:
        if e.from_ not in node_ids:
            issues.append(ValidationIssue("edge_unknown_source", f"Edge references unknown source node '{e.from_}'."))
        if e.to not in node_ids:
            issues.append(ValidationIssue("edge_unknown_target", f"Edge references unknown target node '{e.to}'."))

    for n in flow.nodes:
        for target in _node_internal_targets(n):
            if target not in node_ids:
                issues.append(
                    ValidationIssue("node_unknown_target", f"Node '{n.id}' points at unknown node '{target}'.", n.id)
                )

    # Adjacency for reachability + dead-end checks (edges + node-internal targets).
    adjacency: dict[str, list[str]] = {n.id: [] for n in flow.nodes}
    for e in flow.edges:
        if e.from_ in adjacency:
            adjacency[e.from_].append(e.to)
    for n in flow.nodes:
        for target in _node_internal_targets(n):
            if target in node_ids:
                adjacency[n.id].append(target)

    if starts:
        reachable = {starts[0].id}
        frontier = [starts[0].id]
        while frontier:
            cur = frontier.pop()
            for nxt in adjacency.get(cur, []):
                if nxt not in reachable:
                    reachable.add(nxt)
                    frontier.append(nxt)
        for n in flow.nodes:
            if n.id not in reachable:
                issues.append(ValidationIssue("unreachable_node", f"Node '{n.id}' is unreachable from start.", n.id))

    for n in flow.nodes:
        if isinstance(n, EndNode):
            continue
        if len(adjacency.get(n.id, [])) == 0:
            issues.append(
                ValidationIssue("dead_end", f"Node '{n.id}' has no outgoing path and isn't an end node.", n.id)
            )

    for n in flow.nodes:
        if not isinstance(n, DecisionNode):
            continue
        defaults = [b for b in n.branches if b.when == "default"]
        if len(defaults) == 0:
            issues.append(ValidationIssue("decision_missing_default", f"Decision node '{n.id}' has no 'default' branch.", n.id))
        elif len(defaults) > 1:
            issues.append(
                ValidationIssue("decision_multiple_default", f"Decision node '{n.id}' has more than one 'default' branch.", n.id)
            )

    _check_template(flow.settings.persona_prompt, None, declared_vars, issues)

    for n in flow.nodes:
        if isinstance(n, StartNode):
            _check_template(n.greeting, n.id, declared_vars, issues)
        elif isinstance(n, ConversationNode):
            _check_template(n.objective, n.id, declared_vars, issues)
            if not n.objective.strip():
                issues.append(ValidationIssue("empty_objective", f"Conversation node '{n.id}' has no objective.", n.id))
            for var_name in n.collect:
                if var_name not in declared_vars:
                    issues.append(
                        ValidationIssue(
                            "undeclared_collect_variable",
                            f"Node '{n.id}' collects undeclared variable '{var_name}'.",
                            n.id,
                        )
                    )
        elif isinstance(n, EndNode):
            _check_template(n.closing, n.id, declared_vars, issues)
        elif isinstance(n, LookupNode):
            if not n.connector_id.strip():
                issues.append(ValidationIssue("missing_connector", f"Lookup node '{n.id}' has no connector selected.", n.id))
            _check_template_deep(n.request_template, n.id, declared_vars, issues)
            for var_name in n.response_mapping.values():
                if var_name not in declared_vars:
                    issues.append(
                        ValidationIssue(
                            "undeclared_response_mapping_variable",
                            f"Lookup node '{n.id}' writes response field into undeclared variable '{var_name}'.",
                            n.id,
                        )
                    )

    # start/conversation nodes must have exactly one outgoing edge — the
    # engine's linear advance-on-satisfied logic depends on this.
    for n in flow.nodes:
        if isinstance(n, (StartNode, ConversationNode)):
            count = sum(1 for e in flow.edges if e.from_ == n.id)
            if count != 1:
                issues.append(
                    ValidationIssue(
                        "wrong_outgoing_edge_count",
                        f"Node '{n.id}' must have exactly one outgoing edge, found {count}.",
                        n.id,
                    )
                )

    return issues

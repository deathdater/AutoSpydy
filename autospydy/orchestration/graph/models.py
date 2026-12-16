"""Typed Workflow DAG definition, validation, and risk estimation."""

from __future__ import annotations

from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from autospydy.core.contracts import (
    RiskLevel,
    SideEffectType,
    new_id,
    utc_now_iso,
)
from autospydy.core.security import is_sensitive_key


class RetryPolicy(BaseModel):
    max_attempts: int = 1
    initial_delay_seconds: float = 0.2
    backoff_multiplier: float = 2.0
    retryable_errors: list[str] = Field(
        default_factory=lambda: ["timeout", "connection", "502", "503", "504", "429", "transient"]
    )


class WorkflowNode(BaseModel):
    """Typed node in an AutoSpydy workflow DAG."""

    node_id: str
    node_type: str  # start, end, tool, browser, api, agent, data, if_else, for_each, approval, wait
    name: str
    description: str = ""
    tool_id: str = ""
    provider_id: str = ""
    inputs: dict[str, Any] = Field(default_factory=dict)
    output_key: str = ""
    depends_on: list[str] = Field(default_factory=list)
    condition: dict[str, Any] | None = None
    timeout_seconds: float = 30.0
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    risk_level: RiskLevel = RiskLevel.LOW
    side_effect: SideEffectType = SideEffectType.READ_ONLY
    compensation_tool_id: str = ""
    compensation_inputs: dict[str, Any] = Field(default_factory=dict)
    continue_on_failure: bool = False
    expected_result: str = ""


class WorkflowEdge(BaseModel):
    source: str
    target: str
    condition_label: str = ""


class WorkflowDefinition(BaseModel):
    """Versioned, serializable workflow graph owned by AutoSpydy."""

    schema_version: str = "2.0"
    workflow_id: str = Field(default_factory=lambda: new_id("wfl"))
    project_id: str = "default"
    name: str
    version: int = 1
    description: str = ""
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    variables: dict[str, Any] = Field(default_factory=dict)
    environment: str = "qa"
    required_permissions: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class ValidationIssue(BaseModel):
    node_id: str = ""
    severity: str = "error"  # error, warning
    message: str


class ValidationReport(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    estimated_risk: RiskLevel = RiskLevel.LOW
    topological_order: list[str] = Field(default_factory=list)


class WorkflowValidator:
    """Validates workflow DAG structure, cycles, dependencies, tools, and secret hygiene."""

    def validate(
        self,
        workflow: WorkflowDefinition,
        available_tool_ids: set[str] | None = None,
    ) -> ValidationReport:
        issues: list[ValidationIssue] = []
        node_map: dict[str, WorkflowNode] = {}

        for node in workflow.nodes:
            if node.node_id in node_map:
                issues.append(
                    ValidationIssue(
                        node_id=node.node_id,
                        message=f"Duplicate node_id '{node.node_id}'.",
                    )
                )
            node_map[node.node_id] = node

            # Check for plaintext secrets in node inputs
            for key, val in node.inputs.items():
                if is_sensitive_key(key) and isinstance(val, str) and val and not val.startswith("{{secret:"):
                    issues.append(
                        ValidationIssue(
                            node_id=node.node_id,
                            message=f"Plaintext secret detected in input '{key}'. Use a credential reference ({{{{secret:ref}}}}).",
                        )
                    )

            if available_tool_ids is not None and node.tool_id and node.tool_id not in available_tool_ids:
                issues.append(
                    ValidationIssue(
                        node_id=node.node_id,
                        message=f"Referenced tool '{node.tool_id}' is not registered or enabled.",
                    )
                )

        # Build dependency adjacency from both node.depends_on and workflow.edges
        deps: dict[str, set[str]] = {nid: set() for nid in node_map}
        dependents: dict[str, set[str]] = {nid: set() for nid in node_map}

        for node in workflow.nodes:
            for d in node.depends_on:
                if d not in node_map:
                    issues.append(
                        ValidationIssue(
                            node_id=node.node_id,
                            message=f"Unknown dependency '{d}'.",
                        )
                    )
                else:
                    deps[node.node_id].add(d)
                    dependents[d].add(node.node_id)

        for edge in workflow.edges:
            if edge.source not in node_map or edge.target not in node_map:
                issues.append(
                    ValidationIssue(
                        node_id=edge.target,
                        message=f"Edge references unknown node: {edge.source} -> {edge.target}.",
                    )
                )
            else:
                deps[edge.target].add(edge.source)
                dependents[edge.source].add(edge.target)

        # Kahn's topological sort + cycle detection
        in_degree = {nid: len(d) for nid, d in deps.items()}
        queue = deque(sorted(nid for nid, deg in in_degree.items() if deg == 0))
        topo: list[str] = []

        while queue:
            curr = queue.popleft()
            topo.append(curr)
            for nxt in sorted(dependents[curr]):
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if len(topo) != len(node_map):
            cycle_nodes = [nid for nid in node_map if nid not in topo]
            for nid in cycle_nodes:
                issues.append(
                    ValidationIssue(
                        node_id=nid,
                        message=f"Cycle detected involving node '{nid}'.",
                    )
                )

        # Estimate aggregate risk
        risk_order = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]
        max_risk = RiskLevel.LOW
        for node in workflow.nodes:
            if risk_order.index(node.risk_level) > risk_order.index(max_risk):
                max_risk = node.risk_level

        valid = not any(i.severity == "error" for i in issues)
        return ValidationReport(
            valid=valid,
            issues=issues,
            estimated_risk=max_risk,
            topological_order=topo,
        )

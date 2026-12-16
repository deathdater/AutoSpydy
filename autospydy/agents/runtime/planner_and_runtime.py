"""Natural-language workflow planner and AutoSpydy Native Agent Runtime."""

from __future__ import annotations

import json
from typing import Any

from autospydy.core.contracts import (
    AgentDefinition,
    ModelRequest,
    new_id,
)
from autospydy.core.security import PermissionProfile
from autospydy.models.providers.providers import ModelRouter
from autospydy.observability import EventJournal
from autospydy.orchestration import (
    ExecutionRunResult,
    ValidationReport,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowNode,
    WorkflowValidator,
)
from autospydy.tools.registry.tool_registry import ToolRegistry


class NaturalLanguagePlanner:
    """Translates natural language objectives into validated, typed WorkflowDefinitions."""

    def __init__(
        self,
        model_router: ModelRouter,
        tool_registry: ToolRegistry,
        journal: EventJournal,
        script_registry: Any | None = None,
    ) -> None:
        self.model_router = model_router
        self.tool_registry = tool_registry
        self.journal = journal
        self.script_registry = script_registry
        self.validator = WorkflowValidator()

    def discover_matching_scripts(self, objective: str) -> list[Any]:
        """Search Standard Script Library for ready scripts relevant to the objective."""
        if self.script_registry is None:
            return []
        lower = objective.lower()
        scored: list[tuple[int, Any]] = []
        for script in self.script_registry.list_all():
            score = 0
            for tag in script.tags:
                if tag.lower() in lower:
                    score += 2
            for word in script.name.lower().split():
                if len(word) > 3 and word in lower:
                    score += 1
            if score > 0:
                scored.append((score, script))
        scored.sort(key=lambda pair: -pair[0])
        return [s for _, s in scored[:5]]

    async def plan(
        self,
        objective: str,
        profile: PermissionProfile,
        project_id: str = "default",
        preferred_provider_id: str | None = None,
        execution_id: str | None = None,
    ) -> tuple[WorkflowDefinition, ValidationReport]:
        """Generate and validate a structured WorkflowDefinition from natural language.

        Discovers and reuses matching Standard Scripts from ScriptRegistry before
        falling back to custom generated workflow nodes.
        """
        exec_id = execution_id or new_id("pln")
        visible_tools = self.tool_registry.list_tools(profile=profile, only_enabled=True)
        available_ids = {t.tool_id for t in visible_tools}
        matched_scripts = self.discover_matching_scripts(objective)

        # If a website-health or specific standard script directly satisfies the objective, reuse it!
        lower = objective.lower()
        if (
            self.script_registry is not None
            and matched_scripts
            and ("healthy" in lower or "health" in lower or "broken link" in lower or "screenshot" in lower)
            and not ("failed" in lower and "api" in lower)
        ):
            best = matched_scripts[0]
            import re

            url_match = re.search(r"https?://[^\s\"']+", objective)
            inputs = {"url": url_match.group(0).rstrip(".,)")} if url_match else {}
            wf = self.script_registry.to_workflow_definition(
                best.script_id, inputs=inputs, project_id=project_id
            )
            wf.description = f"Reused standard script '{best.script_id}' for objective: {objective}"
            report = self.validator.validate(wf, available_tool_ids=available_ids)
            self.journal.append(
                execution_id=exec_id,
                workflow_id=wf.workflow_id,
                event_type="plan_generated",
                provider="script_library_match",
                output_summary=f"Reused standard script '{best.script_id}' (valid={report.valid})",
            )
            return wf, report

        tool_summary = [
            {"tool_id": t.tool_id, "description": t.description, "risk": t.risk_level.value}
            for t in visible_tools
        ]

        self.journal.append(
            execution_id=exec_id,
            event_type="task_received",
            input_metadata={
                "objective": objective,
                "visible_tools": [t.tool_id for t in visible_tools],
                "matched_scripts": [s.script_id for s in matched_scripts],
            },
        )

        provider = self.model_router.get_provider("planning", preferred_id=preferred_provider_id)
        request = ModelRequest(
            system_prompt=(
                "You are AutoSpydy's workflow planner. Output strict JSON with keys "
                "'name', 'description', 'nodes', 'edges'. Only reference provided tool_ids. "
                "Never include plaintext secrets or raw executable Python/shell code."
            ),
            messages=[
                {
                    "role": "user",
                    "content": f"Objective: {objective}\nAvailable tools: {json.dumps(tool_summary)}",
                }
            ],
            response_schema={"type": "object", "required": ["name", "nodes"]},
        )
        response = await provider.generate(request)

        raw = response.structured_data
        if raw is None:
            try:
                raw = json.loads(response.content)
            except Exception as exc:
                raise ValueError(f"Model produced malformed non-JSON workflow plan: {exc}") from exc

        if not isinstance(raw, dict) or not raw.get("nodes"):
            raise ValueError("Model plan rejected: missing required 'nodes' array.")

        nodes = [WorkflowNode(**n) for n in raw["nodes"]]
        edges = [WorkflowEdge(**e) for e in raw.get("edges", [])]
        workflow = WorkflowDefinition(
            project_id=project_id,
            name=str(raw.get("name", "Generated Workflow")),
            description=str(raw.get("description", objective)),
            nodes=nodes,
            edges=edges,
        )

        available_ids = {t.tool_id for t in visible_tools}
        report = self.validator.validate(workflow, available_tool_ids=available_ids)
        self.journal.append(
            execution_id=exec_id,
            workflow_id=workflow.workflow_id,
            event_type="plan_generated",
            provider=provider.provider_id,
            output_summary=f"nodes={len(nodes)}, valid={report.valid}, risk={report.estimated_risk.value}",
            error_info="; ".join(i.message for i in report.issues) if not report.valid else "",
        )
        return workflow, report


class NativeAgentRuntime:
    """Executes single-agent or bounded multi-agent specialist workflows under AutoSpydy policy."""

    def __init__(
        self,
        planner: NaturalLanguagePlanner,
        workflow_engine: WorkflowEngine,
        journal: EventJournal,
    ) -> None:
        self.planner = planner
        self.workflow_engine = workflow_engine
        self.journal = journal

    async def plan_and_execute(
        self,
        agent: AgentDefinition,
        objective: str,
        profile: PermissionProfile,
        initial_variables: dict[str, Any] | None = None,
        project_id: str = "default",
    ) -> tuple[WorkflowDefinition, ValidationReport, ExecutionRunResult]:
        """Plan a workflow from natural language and run it under the agent's PermissionProfile."""
        exec_id = new_id("exe")
        workflow, report = await self.planner.plan(
            objective=objective,
            profile=profile,
            project_id=project_id,
            preferred_provider_id=agent.model_provider_id,
            execution_id=exec_id,
        )
        if not report.valid:
            result = ExecutionRunResult(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                trace_id=new_id("trc"),
                status=ExecutionRunResult.__annotations__["status"],  # unused; overridden below
            ) if False else await self.workflow_engine.execute(
                workflow, profile=profile, initial_variables=initial_variables, execution_id=exec_id
            )
            return workflow, report, result

        result = await self.workflow_engine.execute(
            workflow,
            profile=profile,
            initial_variables=initial_variables,
            execution_id=exec_id,
        )
        return workflow, report, result

    async def run_specialist_handoff(
        self,
        agents: list[AgentDefinition],
        workflow: WorkflowDefinition,
        profile: PermissionProfile,
        initial_variables: dict[str, Any] | None = None,
        max_handoffs: int = 5,
    ) -> ExecutionRunResult:
        """Coordinate specialist agents across workflow phases with cycle & handoff limits."""
        if len(agents) > max_handoffs:
            raise ValueError(
                f"Specialist handoff count ({len(agents)}) exceeds max_handoffs ({max_handoffs})."
            )
        seen_ids: set[str] = set()
        exec_id = new_id("exe")
        for idx, ag in enumerate(agents):
            if ag.agent_id in seen_ids:
                raise ValueError(f"Agent handoff cycle detected for '{ag.agent_id}'.")
            seen_ids.add(ag.agent_id)
            self.journal.append(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                agent_id=ag.agent_id,
                event_type="agent_selected",
                output_summary=f"Stage {idx + 1}: {ag.name} (role={ag.role})",
            )
        return await self.workflow_engine.execute(
            workflow,
            profile=profile,
            initial_variables=initial_variables,
            execution_id=exec_id,
        )

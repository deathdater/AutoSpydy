"""Native DAG WorkflowEngine with parallel branches, retries, checkpoints, approvals, and compensation."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from autospydy.core.contracts import (
    ApprovalRequest,
    AutonomyMode,
    NodeStatus,
    SideEffectType,
    WorkflowStatus,
    new_id,
    utc_now_iso,
)
from autospydy.core.events import EventBus
from autospydy.core.security import (
    CredentialManager,
    PermissionEngine,
    PermissionProfile,
    sanitize_mapping,
)
from autospydy.observability import EventJournal
from autospydy.orchestration.approvals.approval_manager import (
    ApprovalDeniedError,
    ApprovalManager,
)
from autospydy.orchestration.checkpoints.checkpoint_store import (
    CheckpointStore,
    WorkflowCheckpoint,
)
from autospydy.orchestration.graph.models import (
    WorkflowDefinition,
    WorkflowNode,
    WorkflowValidator,
)
from autospydy.persistence import DatabaseManager
from autospydy.tools.registry.tool_registry import ToolRegistry

_EXPR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.:-]+)\s*\}\}")


def _lookup_path(context: dict[str, Any], path: str, credentials: CredentialManager | None) -> Any:
    if path.startswith("secret:") and credentials is not None:
        ref = path.split(":", 1)[1]
        val = credentials.get_secret(ref)
        return val if val is not None else ""
    parts = path.split(".")
    curr: Any = context
    for part in parts:
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        elif isinstance(curr, list) and part.isdigit() and int(part) < len(curr):
            curr = curr[int(part)]
        else:
            return None
    return curr


def resolve_templates(
    obj: Any, context: dict[str, Any], credentials: CredentialManager | None = None
) -> Any:
    """Resolve {{var}} and {{nodes.id.field}} templates safely."""
    if isinstance(obj, str):
        full = _EXPR_RE.fullmatch(obj.strip())
        if full:
            val = _lookup_path(context, full.group(1), credentials)
            return val if val is not None else obj
        return _EXPR_RE.sub(
            lambda m: str(_lookup_path(context, m.group(1), credentials) or m.group(0)),
            obj,
        )
    if isinstance(obj, dict):
        return {k: resolve_templates(v, context, credentials) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve_templates(v, context, credentials) for v in obj]
    return obj


@dataclass
class ExecutionRunResult:
    """Summary of a completed, failed, paused, or cancelled workflow execution."""

    execution_id: str
    workflow_id: str
    trace_id: str
    status: WorkflowStatus
    node_statuses: dict[str, NodeStatus] = field(default_factory=dict)
    node_results: dict[str, Any] = field(default_factory=dict)
    variables: dict[str, Any] = field(default_factory=dict)
    compensated_nodes: list[str] = field(default_factory=list)
    error: str = ""
    duration_ms: int = 0


class WorkflowEngine:
    """AutoSpydy-owned deterministic & agentic DAG execution engine."""

    def __init__(
        self,
        db: DatabaseManager,
        tool_registry: ToolRegistry,
        permission_engine: PermissionEngine,
        approval_manager: ApprovalManager,
        checkpoint_store: CheckpointStore,
        journal: EventJournal,
        credentials: CredentialManager | None = None,
        event_bus: EventBus | None = None,
        max_parallel_nodes: int = 4,
    ) -> None:
        self.db = db
        self.tools = tool_registry
        self.permissions = permission_engine
        self.approvals = approval_manager
        self.checkpoints = checkpoint_store
        self.journal = journal
        self.credentials = credentials
        self.event_bus = event_bus
        self.validator = WorkflowValidator()
        self.max_parallel_nodes = max(1, max_parallel_nodes)
        self._cancel_flags: dict[str, asyncio.Event] = {}

    def cancel_execution(self, execution_id: str) -> None:
        flag = self._cancel_flags.get(execution_id)
        if flag is not None:
            flag.set()

    def save_workflow(self, workflow: WorkflowDefinition, change_note: str = "") -> WorkflowDefinition:
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO workflows (
                    id, project_id, name, version, description, definition_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    version=excluded.version,
                    description=excluded.description,
                    definition_json=excluded.definition_json,
                    updated_at=excluded.updated_at
                """,
                (
                    workflow.workflow_id,
                    workflow.project_id,
                    workflow.name,
                    workflow.version,
                    workflow.description,
                    workflow.model_dump_json(),
                    workflow.created_at,
                    utc_now_iso(),
                ),
            )
            c.execute(
                """
                INSERT INTO workflow_versions (id, workflow_id, version, definition_json, change_note, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("wfv"),
                    workflow.workflow_id,
                    workflow.version,
                    workflow.model_dump_json(),
                    change_note,
                    utc_now_iso(),
                ),
            )
        return workflow

    async def execute(
        self,
        workflow: WorkflowDefinition,
        profile: PermissionProfile | None = None,
        initial_variables: dict[str, Any] | None = None,
        execution_id: str | None = None,
        resume_checkpoint: WorkflowCheckpoint | None = None,
        allow_non_idempotent_replay: bool = False,
        stop_after_node_id: str | None = None,
    ) -> ExecutionRunResult:
        """Validate and execute a WorkflowDefinition with parallel branches, checkpoints, and recovery."""
        eff_profile = profile or PermissionProfile()
        exec_id = execution_id or (resume_checkpoint.execution_id if resume_checkpoint else new_id("exe"))
        trace_id = new_id("trc")
        t0 = time.monotonic()

        cancel_flag = asyncio.Event()
        self._cancel_flags[exec_id] = cancel_flag

        # Validate DAG
        available_ids = {t.tool_id for t in self.tools.list_tools(only_enabled=True)}
        report = self.validator.validate(workflow, available_tool_ids=available_ids)
        self.journal.append(
            execution_id=exec_id,
            workflow_id=workflow.workflow_id,
            workflow_version=workflow.version,
            trace_id=trace_id,
            event_type="workflow_validated",
            output_summary=f"valid={report.valid}, risk={report.estimated_risk.value}",
            error_info="; ".join(i.message for i in report.issues) if not report.valid else "",
        )
        if not report.valid:
            msg = "; ".join(i.message for i in report.issues)
            return ExecutionRunResult(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                trace_id=trace_id,
                status=WorkflowStatus.FAILED,
                error=f"Workflow validation failed: {msg}",
            )

        if eff_profile.autonomy_mode == AutonomyMode.SUGGEST_ONLY:
            return ExecutionRunResult(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                trace_id=trace_id,
                status=WorkflowStatus.CANCELLED,
                error="SUGGEST_ONLY mode: workflow validated and proposed, not executed.",
            )

        # Persist initial execution row
        variables: dict[str, Any] = dict(workflow.variables)
        if initial_variables:
            variables.update(initial_variables)
        node_results: dict[str, Any] = {}
        completed_set: set[str] = set()
        retry_counts: dict[str, int] = {}

        if resume_checkpoint is not None:
            completed_set = set(resume_checkpoint.completed_nodes)
            node_results = dict(resume_checkpoint.node_results)
            variables.update(resume_checkpoint.variables)
            retry_counts = dict(resume_checkpoint.retry_counts)
            self.journal.append(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                workflow_version=workflow.version,
                trace_id=trace_id,
                event_type="workflow_resumed",
                output_summary=f"Resumed from checkpoint {resume_checkpoint.checkpoint_id} ({len(completed_set)} completed)",
            )

        self._upsert_execution_row(
            exec_id, workflow, trace_id, WorkflowStatus.RUNNING, eff_profile.autonomy_mode.value, variables
        )

        # Build dependency map
        node_map = {n.node_id: n for n in workflow.nodes}
        deps: dict[str, set[str]] = {n.node_id: set(n.depends_on) for n in workflow.nodes}
        for edge in workflow.edges:
            deps[edge.target].add(edge.source)

        node_statuses: dict[str, NodeStatus] = {
            nid: (NodeStatus.COMPLETED if nid in completed_set else NodeStatus.PENDING)
            for nid in node_map
        }
        executed_this_run: list[WorkflowNode] = []
        compensated: list[str] = []
        final_status = WorkflowStatus.COMPLETED
        final_error = ""
        sem = asyncio.Semaphore(self.max_parallel_nodes)

        try:
            while True:
                if cancel_flag.is_set():
                    final_status = WorkflowStatus.CANCELLED
                    break

                ready = [
                    node_map[nid]
                    for nid, st in node_statuses.items()
                    if st == NodeStatus.PENDING and deps[nid].issubset(completed_set)
                ]
                if not ready:
                    break

                async def _run_one(node: WorkflowNode) -> tuple[WorkflowNode, bool, str]:
                    async with sem:
                        return await self._execute_node(
                            node=node,
                            workflow=workflow,
                            exec_id=exec_id,
                            trace_id=trace_id,
                            profile=eff_profile,
                            variables=variables,
                            node_results=node_results,
                            retry_counts=retry_counts,
                            node_statuses=node_statuses,
                            allow_non_idempotent_replay=allow_non_idempotent_replay,
                        )

                batch_results = await asyncio.gather(*(_run_one(n) for n in ready))
                failed_node: tuple[WorkflowNode, str] | None = None

                for node, ok, err in batch_results:
                    if ok:
                        completed_set.add(node.node_id)
                        executed_this_run.append(node)
                    else:
                        if node.continue_on_failure:
                            # Mark as completed for downstream scheduling while recording failure
                            completed_set.add(node.node_id)
                            node_results[node.node_id] = {"status": "FAILED", "error": err}
                            if not final_error:
                                final_error = f"Optional/notification node '{node.node_id}' failed: {err}"
                        else:
                            failed_node = (node, err)

                # Persist durable checkpoint after every wave
                pending_ids = [nid for nid, st in node_statuses.items() if st == NodeStatus.PENDING]
                chk = WorkflowCheckpoint(
                    execution_id=exec_id,
                    workflow_id=workflow.workflow_id,
                    workflow_version=workflow.version,
                    completed_nodes=sorted(completed_set),
                    pending_nodes=pending_ids,
                    node_results=node_results,
                    variables=variables,
                    retry_counts=retry_counts,
                )
                self.checkpoints.save(chk)
                self.journal.append(
                    execution_id=exec_id,
                    workflow_id=workflow.workflow_id,
                    workflow_version=workflow.version,
                    trace_id=trace_id,
                    event_type="checkpoint_created",
                    output_summary=f"{chk.checkpoint_id}: {len(completed_set)} done, {len(pending_ids)} pending",
                )

                if failed_node is not None:
                    fnode, ferr = failed_node
                    final_status = WorkflowStatus.FAILED
                    final_error = f"Node '{fnode.node_id}' failed: {ferr}"
                    # Attempt explicit compensating actions in reverse execution order
                    compensated = await self._run_compensations(
                        executed_this_run, workflow, exec_id, trace_id, eff_profile, variables, node_results
                    )
                    break

                if stop_after_node_id and stop_after_node_id in completed_set:
                    final_status = WorkflowStatus.PAUSED
                    self.journal.append(
                        execution_id=exec_id,
                        workflow_id=workflow.workflow_id,
                        workflow_version=workflow.version,
                        trace_id=trace_id,
                        event_type="workflow_paused",
                        output_summary=f"Paused after node '{stop_after_node_id}' with durable checkpoint.",
                    )
                    break
        except ApprovalDeniedError as exc:
            final_status = WorkflowStatus.CANCELLED
            final_error = str(exc)
        except Exception as exc:
            final_status = WorkflowStatus.FAILED
            final_error = str(exc)
        finally:
            self._cancel_flags.pop(exec_id, None)

        # If workflow finished without fatal halt, check for non-fatal failed nodes -> PARTIAL_SUCCESS
        if final_status == WorkflowStatus.COMPLETED and any(
            st == NodeStatus.FAILED for st in node_statuses.values()
        ):
            final_status = WorkflowStatus.PARTIAL_SUCCESS

        dur_ms = int((time.monotonic() - t0) * 1000)
        self._upsert_execution_row(
            exec_id,
            workflow,
            trace_id,
            final_status,
            eff_profile.autonomy_mode.value,
            variables,
            finished_at=utc_now_iso(),
            duration_ms=dur_ms,
            error_message=final_error,
        )
        self.journal.append(
            execution_id=exec_id,
            workflow_id=workflow.workflow_id,
            workflow_version=workflow.version,
            trace_id=trace_id,
            event_type=f"workflow_{final_status.value.lower()}",
            duration_ms=dur_ms,
            state_after=final_status.value,
            error_info=final_error,
        )
        return ExecutionRunResult(
            execution_id=exec_id,
            workflow_id=workflow.workflow_id,
            trace_id=trace_id,
            status=final_status,
            node_statuses=node_statuses,
            node_results=node_results,
            variables=variables,
            compensated_nodes=compensated,
            error=final_error,
            duration_ms=dur_ms,
        )

    async def _execute_node(
        self,
        node: WorkflowNode,
        workflow: WorkflowDefinition,
        exec_id: str,
        trace_id: str,
        profile: PermissionProfile,
        variables: dict[str, Any],
        node_results: dict[str, Any],
        retry_counts: dict[str, int],
        node_statuses: dict[str, NodeStatus],
        allow_non_idempotent_replay: bool,
    ) -> tuple[WorkflowNode, bool, str]:
        context = {**variables, "nodes": node_results}
        resolved_inputs = resolve_templates(node.inputs, context, self.credentials)

        # Control nodes
        if node.node_type in ("start", "end"):
            node_statuses[node.node_id] = NodeStatus.COMPLETED
            node_results[node.node_id] = {"status": "ok"}
            return node, True, ""

        if node.node_type == "wait":
            secs = float(resolved_inputs.get("seconds", 0.05))
            await asyncio.sleep(secs)
            node_statuses[node.node_id] = NodeStatus.COMPLETED
            node_results[node.node_id] = {"waited_seconds": secs}
            return node, True, ""

        if node.node_type == "approval":
            req = ApprovalRequest(
                execution_id=exec_id,
                node_id=node.node_id,
                proposed_action=node.name,
                reason=node.description or "Explicit workflow approval gate",
                target=str(resolved_inputs.get("target", node.node_id)),
                input_summary=sanitize_mapping(resolved_inputs),
                risk_level=node.risk_level,
                side_effect=node.side_effect,
            )
            node_statuses[node.node_id] = NodeStatus.WAITING_APPROVAL
            dec = await self.approvals.request_approval(req)
            if not dec.approved:
                node_statuses[node.node_id] = NodeStatus.CANCELLED
                raise ApprovalDeniedError(f"Approval rejected for node '{node.node_id}': {dec.comment}")
            node_statuses[node.node_id] = NodeStatus.COMPLETED
            node_results[node.node_id] = {"approved": True, "scope": dec.scope}
            return node, True, ""

        # Tool-backed node (browser, api, data, agent, system, mcp)
        tool_def = self.tools.get_definition(node.tool_id)
        if tool_def is None:
            node_statuses[node.node_id] = NodeStatus.FAILED
            return node, False, f"Tool '{node.tool_id}' not found."

        target = str(resolved_inputs.get("url") or resolved_inputs.get("path") or node.node_id)
        http_method = str(resolved_inputs.get("method", ""))
        perm = self.permissions.check_tool_invocation(
            tool_def, profile, target=target, http_method=http_method
        )
        if not perm.allowed:
            node_statuses[node.node_id] = NodeStatus.FAILED
            return node, False, perm.reason

        approval_granted = False
        if perm.requires_approval:
            req = ApprovalRequest(
                execution_id=exec_id,
                node_id=node.node_id,
                proposed_action=node.tool_id,
                reason=perm.reason,
                target=target,
                input_summary=sanitize_mapping(resolved_inputs),
                expected_outcome=node.expected_result,
                potential_side_effects=f"side_effect={tool_def.side_effect.value}",
                risk_level=perm.risk_level,
                side_effect=tool_def.side_effect,
            )
            node_statuses[node.node_id] = NodeStatus.WAITING_APPROVAL
            dec = await self.approvals.request_approval(req)
            if not dec.approved:
                node_statuses[node.node_id] = NodeStatus.CANCELLED
                raise ApprovalDeniedError(f"User rejected '{node.tool_id}' on '{target}'.")
            if dec.edited_inputs:
                resolved_inputs.update(dec.edited_inputs)
            approval_granted = True

        # Retry loop with exponential backoff
        policy = node.retry_policy
        delay = policy.initial_delay_seconds
        last_err = ""
        for attempt in range(1, max(1, policy.max_attempts) + 1):
            node_statuses[node.node_id] = NodeStatus.RUNNING if attempt == 1 else NodeStatus.RETRYING
            res = await self.tools.invoke(
                tool_id=node.tool_id,
                inputs=resolved_inputs,
                profile=profile,
                execution_id=exec_id,
                task_id=node.node_id,
                trace_id=trace_id,
                approval_granted=approval_granted,
            )
            if res.success:
                node_statuses[node.node_id] = NodeStatus.COMPLETED
                node_results[node.node_id] = res.output
                if node.output_key:
                    variables[node.output_key] = res.output
                return node, True, ""

            last_err = res.error
            retry_counts[node.node_id] = attempt
            retryable = any(tok in last_err.lower() for tok in policy.retryable_errors)
            if attempt < policy.max_attempts and retryable:
                self.journal.append(
                    execution_id=exec_id,
                    workflow_id=workflow.workflow_id,
                    task_id=node.node_id,
                    trace_id=trace_id,
                    event_type="retry_attempted",
                    tool=node.tool_id,
                    output_summary=f"Attempt {attempt}/{policy.max_attempts} failed ({last_err}); retrying in {delay:.2f}s",
                )
                await asyncio.sleep(delay)
                delay *= policy.backoff_multiplier
            else:
                break

        node_statuses[node.node_id] = NodeStatus.FAILED
        return node, False, last_err

    async def _run_compensations(
        self,
        executed_nodes: list[WorkflowNode],
        workflow: WorkflowDefinition,
        exec_id: str,
        trace_id: str,
        profile: PermissionProfile,
        variables: dict[str, Any],
        node_results: dict[str, Any],
    ) -> list[str]:
        compensated: list[str] = []
        context = {**variables, "nodes": node_results}
        for node in reversed(executed_nodes):
            if not node.compensation_tool_id:
                continue
            comp_inputs = resolve_templates(node.compensation_inputs, context, self.credentials)
            res = await self.tools.invoke(
                tool_id=node.compensation_tool_id,
                inputs=comp_inputs,
                profile=profile,
                execution_id=exec_id,
                task_id=node.node_id,
                trace_id=trace_id,
                approval_granted=True,
            )
            self.journal.append(
                execution_id=exec_id,
                workflow_id=workflow.workflow_id,
                task_id=node.node_id,
                trace_id=trace_id,
                event_type="compensation_attempted",
                tool=node.compensation_tool_id,
                output_summary=f"success={res.success}",
                error_info=res.error,
            )
            if res.success:
                compensated.append(node.node_id)
        return compensated

    def _upsert_execution_row(
        self,
        exec_id: str,
        workflow: WorkflowDefinition,
        trace_id: str,
        status: WorkflowStatus,
        autonomy_mode: str,
        variables: dict[str, Any],
        finished_at: str | None = None,
        duration_ms: int = 0,
        error_message: str = "",
    ) -> None:
        safe_vars = sanitize_mapping(variables)
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO executions (
                    id, project_id, workflow_id, workflow_version, trace_id, status,
                    autonomy_mode, started_at, finished_at, duration_ms,
                    variables_json, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status,
                    finished_at=excluded.finished_at,
                    duration_ms=excluded.duration_ms,
                    variables_json=excluded.variables_json,
                    error_message=excluded.error_message
                """,
                (
                    exec_id,
                    workflow.project_id,
                    workflow.workflow_id,
                    workflow.version,
                    trace_id,
                    status.value,
                    autonomy_mode,
                    utc_now_iso(),
                    finished_at,
                    duration_ms,
                    json.dumps(safe_vars, ensure_ascii=False),
                    error_message,
                ),
            )

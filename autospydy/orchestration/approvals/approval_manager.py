"""Human-in-the-loop ApprovalManager with persistence and strict no-consent-on-timeout."""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Callable

from autospydy.core.contracts import ApprovalDecision, ApprovalRequest, utc_now_iso
from autospydy.core.events import EventBus
from autospydy.observability import EventJournal
from autospydy.persistence import DatabaseManager


class ApprovalDeniedError(PermissionError):
    """Raised when a human rejects an approval request or approval times out."""


class ApprovalManager:
    """Manages pending approvals, workflow-scoped grants, and persisted audit decisions.

    Never interprets a timeout or missing approval as consent.
    """

    def __init__(
        self,
        db: DatabaseManager,
        journal: EventJournal,
        event_bus: EventBus | None = None,
        auto_handler: Callable[[ApprovalRequest], ApprovalDecision] | None = None,
    ) -> None:
        self.db = db
        self.journal = journal
        self.event_bus = event_bus
        self.auto_handler = auto_handler
        self._lock = threading.RLock()
        self._pending: dict[str, tuple[ApprovalRequest, asyncio.Event, asyncio.AbstractEventLoop]] = {}
        self._decisions: dict[str, ApprovalDecision] = {}
        self._workflow_grants: dict[str, set[str]] = {}

    def has_workflow_grant(self, execution_id: str, action_key: str) -> bool:
        with self._lock:
            return action_key in self._workflow_grants.get(execution_id, set())

    async def request_approval(
        self,
        request: ApprovalRequest,
        timeout_seconds: float = 300.0,
    ) -> ApprovalDecision:
        """Persist approval request, emit event, and wait for an explicit human decision."""
        action_key = f"{request.proposed_action}:{request.target}"
        if self.has_workflow_grant(request.execution_id, action_key):
            return ApprovalDecision(
                approval_id=request.approval_id,
                approved=True,
                scope="workflow",
                decided_by="workflow_grant",
                comment="Previously approved for this workflow.",
            )

        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO approvals (
                    approval_id, execution_id, node_id, agent_id, request_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (
                    request.approval_id,
                    request.execution_id,
                    request.node_id,
                    request.agent_id,
                    request.model_dump_json(),
                    request.created_at,
                ),
            )

        self.journal.append(
            execution_id=request.execution_id,
            task_id=request.node_id,
            agent_id=request.agent_id,
            event_type="approval_requested",
            tool=request.proposed_action,
            input_metadata={
                "target": request.target,
                "risk_level": request.risk_level.value,
                "reason": request.reason,
            },
            state_after="WAITING_APPROVAL",
        )
        if self.event_bus:
            self.event_bus.publish(
                "approval.requested",
                request.model_dump(),
                source="approval",
                execution_id=request.execution_id,
            )

        # Optional test/automation callback
        if self.auto_handler is not None:
            decision = self.auto_handler(request)
            self._record_decision(request, decision)
            return decision

        loop = asyncio.get_running_loop()
        waiter = asyncio.Event()
        with self._lock:
            self._pending[request.approval_id] = (request, waiter, loop)

        try:
            await asyncio.wait_for(waiter.wait(), timeout=timeout_seconds)
            with self._lock:
                decision = self._decisions.get(request.approval_id)
            if decision is None:
                decision = ApprovalDecision(
                    approval_id=request.approval_id,
                    approved=False,
                    scope="reject",
                    comment="No decision recorded; treated as rejected.",
                )
            return decision
        except asyncio.TimeoutError:
            decision = ApprovalDecision(
                approval_id=request.approval_id,
                approved=False,
                scope="reject",
                decided_by="system_timeout",
                comment="Approval timed out; timeout is never treated as consent.",
            )
            self._record_decision(request, decision)
            return decision
        finally:
            with self._lock:
                self._pending.pop(request.approval_id, None)

    def submit_decision(self, decision: ApprovalDecision) -> None:
        """Submit a user decision from the GUI or API thread."""
        with self._lock:
            entry = self._pending.get(decision.approval_id)
            self._decisions[decision.approval_id] = decision
        if entry:
            request, waiter, loop = entry
            self._record_decision(request, decision)
            loop.call_soon_threadsafe(waiter.set)
        else:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE approvals SET decision_json=?, status=?, decided_at=? WHERE approval_id=?",
                    (
                        decision.model_dump_json(),
                        "APPROVED" if decision.approved else "REJECTED",
                        utc_now_iso(),
                        decision.approval_id,
                    ),
                )

    def _record_decision(self, request: ApprovalRequest, decision: ApprovalDecision) -> None:
        if decision.approved and decision.scope == "workflow":
            action_key = f"{request.proposed_action}:{request.target}"
            with self._lock:
                self._workflow_grants.setdefault(request.execution_id, set()).add(action_key)

        with self.db.transaction() as c:
            c.execute(
                "UPDATE approvals SET decision_json=?, status=?, decided_at=? WHERE approval_id=?",
                (
                    decision.model_dump_json(),
                    "APPROVED" if decision.approved else "REJECTED",
                    decision.decided_at,
                    request.approval_id,
                ),
            )

        self.journal.append(
            execution_id=request.execution_id,
            task_id=request.node_id,
            agent_id=request.agent_id,
            event_type="approval_granted" if decision.approved else "approval_denied",
            tool=request.proposed_action,
            output_summary=decision.comment or ("Approved" if decision.approved else "Rejected"),
            state_before="WAITING_APPROVAL",
            state_after="RUNNING" if decision.approved else "CANCELLED",
        )
        if self.event_bus:
            self.event_bus.publish(
                "approval.decided",
                decision.model_dump(),
                source="approval",
                execution_id=request.execution_id,
            )

    def list_pending(self) -> list[ApprovalRequest]:
        rows = self.db.conn().execute(
            "SELECT request_json FROM approvals WHERE status='PENDING' ORDER BY created_at ASC"
        ).fetchall()
        return [ApprovalRequest(**json.loads(r["request_json"])) for r in rows]

"""Append-only, hash-chained execution EventJournal persisted in SQLite."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.core.events import EventBus
from autospydy.core.security import sanitize_mapping
from autospydy.persistence import DatabaseManager


class JournalEvent(BaseModel):
    """Structured audit/observability record in AutoSpydy's append-only journal."""

    event_id: str = Field(default_factory=lambda: new_id("evt"))
    timestamp: str = Field(default_factory=utc_now_iso)
    execution_id: str
    workflow_id: str = ""
    workflow_version: int = 1
    task_id: str = ""
    agent_id: str = ""
    parent_event_id: str = ""
    trace_id: str = ""
    event_type: str
    provider: str = ""
    tool: str = ""
    input_metadata: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ""
    duration_ms: int = 0
    state_before: str = ""
    state_after: str = ""
    error_info: str = ""
    evidence_refs: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str = ""
    event_hash: str = ""


class EventJournal:
    """Append-only tamper-evident event store supporting timeline reconstruction."""

    GENESIS_HASH = "0" * 64

    def __init__(self, db: DatabaseManager, event_bus: EventBus | None = None) -> None:
        self.db = db
        self.event_bus = event_bus

    @staticmethod
    def _compute_hash(prev_hash: str, payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(f"{prev_hash}|{canonical}".encode("utf-8")).hexdigest()

    def append(
        self,
        execution_id: str,
        event_type: str,
        workflow_id: str = "",
        workflow_version: int = 1,
        task_id: str = "",
        agent_id: str = "",
        parent_event_id: str = "",
        trace_id: str = "",
        provider: str = "",
        tool: str = "",
        input_metadata: dict[str, Any] | None = None,
        output_summary: str = "",
        duration_ms: int = 0,
        state_before: str = "",
        state_after: str = "",
        error_info: str = "",
        evidence_refs: dict[str, Any] | None = None,
    ) -> JournalEvent:
        """Sanitize, hash-chain, and append an immutable event record."""
        sanitized_input = sanitize_mapping(input_metadata or {})
        sanitized_evidence = sanitize_mapping(evidence_refs or {})
        event_id = new_id("evt")
        ts = utc_now_iso()

        with self.db.transaction() as c:
            last = c.execute(
                "SELECT event_hash FROM event_journal WHERE execution_id=? ORDER BY seq DESC LIMIT 1",
                (execution_id,),
            ).fetchone()
            prev_hash = str(last["event_hash"]) if last else self.GENESIS_HASH
            core_payload = {
                "event_id": event_id,
                "timestamp": ts,
                "execution_id": execution_id,
                "workflow_id": workflow_id,
                "workflow_version": workflow_version,
                "task_id": task_id,
                "agent_id": agent_id,
                "parent_event_id": parent_event_id,
                "trace_id": trace_id,
                "event_type": event_type,
                "provider": provider,
                "tool": tool,
                "input_metadata": sanitized_input,
                "output_summary": str(output_summary)[:1000],
                "duration_ms": duration_ms,
                "state_before": state_before,
                "state_after": state_after,
                "error_info": str(error_info)[:1000],
                "evidence_refs": sanitized_evidence,
            }
            event_hash = self._compute_hash(prev_hash, core_payload)
            c.execute(
                """
                INSERT INTO event_journal (
                    event_id, timestamp, execution_id, workflow_id, workflow_version,
                    task_id, agent_id, parent_event_id, trace_id, event_type,
                    provider, tool, input_json, output_summary, duration_ms,
                    state_before, state_after, error_info, evidence_json,
                    prev_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    ts,
                    execution_id,
                    workflow_id,
                    workflow_version,
                    task_id,
                    agent_id,
                    parent_event_id,
                    trace_id,
                    event_type,
                    provider,
                    tool,
                    json.dumps(sanitized_input, ensure_ascii=False),
                    core_payload["output_summary"],
                    duration_ms,
                    state_before,
                    state_after,
                    core_payload["error_info"],
                    json.dumps(sanitized_evidence, ensure_ascii=False),
                    prev_hash,
                    event_hash,
                ),
            )

        ev = JournalEvent(**core_payload, prev_hash=prev_hash, event_hash=event_hash)
        if self.event_bus:
            self.event_bus.publish(
                "journal.event",
                ev.model_dump(),
                source=provider or "journal",
                execution_id=execution_id,
            )
        return ev

    def list_events(
        self,
        execution_id: str | None = None,
        event_type: str | None = None,
        limit: int = 500,
    ) -> list[JournalEvent]:
        clauses: list[str] = []
        params: list[Any] = []
        if execution_id:
            clauses.append("execution_id=?")
            params.append(execution_id)
        if event_type:
            clauses.append("event_type=?")
            params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.db.conn().execute(
            f"SELECT * FROM event_journal {where} ORDER BY seq ASC LIMIT ?",
            (*params, limit),
        ).fetchall()
        return [
            JournalEvent(
                event_id=r["event_id"],
                timestamp=r["timestamp"],
                execution_id=r["execution_id"],
                workflow_id=r["workflow_id"],
                workflow_version=int(r["workflow_version"]),
                task_id=r["task_id"],
                agent_id=r["agent_id"],
                parent_event_id=r["parent_event_id"],
                trace_id=r["trace_id"],
                event_type=r["event_type"],
                provider=r["provider"],
                tool=r["tool"],
                input_metadata=json.loads(r["input_json"] or "{}"),
                output_summary=r["output_summary"],
                duration_ms=int(r["duration_ms"]),
                state_before=r["state_before"],
                state_after=r["state_after"],
                error_info=r["error_info"],
                evidence_refs=json.loads(r["evidence_json"] or "{}"),
                prev_hash=r["prev_hash"],
                event_hash=r["event_hash"],
            )
            for r in rows
        ]

    def verify_integrity(self, execution_id: str) -> tuple[bool, str]:
        """Verify the SHA-256 hash chain for an execution's journal events."""
        events = self.list_events(execution_id=execution_id, limit=10000)
        expected_prev = self.GENESIS_HASH
        for ev in events:
            if ev.prev_hash != expected_prev:
                return False, f"Broken hash chain at {ev.event_id}: prev_hash mismatch."
            core_payload = {
                "event_id": ev.event_id,
                "timestamp": ev.timestamp,
                "execution_id": ev.execution_id,
                "workflow_id": ev.workflow_id,
                "workflow_version": ev.workflow_version,
                "task_id": ev.task_id,
                "agent_id": ev.agent_id,
                "parent_event_id": ev.parent_event_id,
                "trace_id": ev.trace_id,
                "event_type": ev.event_type,
                "provider": ev.provider,
                "tool": ev.tool,
                "input_metadata": ev.input_metadata,
                "output_summary": ev.output_summary,
                "duration_ms": ev.duration_ms,
                "state_before": ev.state_before,
                "state_after": ev.state_after,
                "error_info": ev.error_info,
                "evidence_refs": ev.evidence_refs,
            }
            recomputed = self._compute_hash(ev.prev_hash, core_payload)
            if recomputed != ev.event_hash:
                return False, f"Tampered event detected at {ev.event_id}."
            expected_prev = ev.event_hash
        return True, f"Verified {len(events)} hash-chained event(s)."

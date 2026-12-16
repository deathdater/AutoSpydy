"""Durable SQLite checkpoint storage for pause/resume and crash recovery."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.core.security import sanitize_mapping
from autospydy.persistence import DatabaseManager


class WorkflowCheckpoint(BaseModel):
    """Serializable execution snapshot persisted after each node transition."""

    checkpoint_id: str = Field(default_factory=lambda: new_id("chk"))
    execution_id: str
    workflow_id: str
    workflow_version: int = 1
    completed_nodes: list[str] = Field(default_factory=list)
    pending_nodes: list[str] = Field(default_factory=list)
    node_results: dict[str, Any] = Field(default_factory=dict)
    variables: dict[str, Any] = Field(default_factory=dict)
    retry_counts: dict[str, int] = Field(default_factory=dict)
    approvals: dict[str, bool] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class CheckpointStore:
    """Persists and restores WorkflowCheckpoints from SQLite."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def save(self, checkpoint: WorkflowCheckpoint) -> WorkflowCheckpoint:
        safe_vars = sanitize_mapping(checkpoint.variables)
        safe_results = sanitize_mapping(checkpoint.node_results)
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO checkpoints (
                    id, execution_id, workflow_id, workflow_version,
                    completed_nodes_json, pending_nodes_json, node_results_json,
                    variables_json, retry_counts_json, approvals_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    checkpoint.checkpoint_id,
                    checkpoint.execution_id,
                    checkpoint.workflow_id,
                    checkpoint.workflow_version,
                    json.dumps(checkpoint.completed_nodes),
                    json.dumps(checkpoint.pending_nodes),
                    json.dumps(safe_results, ensure_ascii=False),
                    json.dumps(safe_vars, ensure_ascii=False),
                    json.dumps(checkpoint.retry_counts),
                    json.dumps(checkpoint.approvals),
                    checkpoint.created_at,
                ),
            )
        return checkpoint

    def get_latest(self, execution_id: str) -> WorkflowCheckpoint | None:
        row = self.db.conn().execute(
            "SELECT * FROM checkpoints WHERE execution_id=? ORDER BY created_at DESC LIMIT 1",
            (execution_id,),
        ).fetchone()
        if not row:
            return None
        return WorkflowCheckpoint(
            checkpoint_id=row["id"],
            execution_id=row["execution_id"],
            workflow_id=row["workflow_id"],
            workflow_version=int(row["workflow_version"]),
            completed_nodes=json.loads(row["completed_nodes_json"]),
            pending_nodes=json.loads(row["pending_nodes_json"]),
            node_results=json.loads(row["node_results_json"]),
            variables=json.loads(row["variables_json"]),
            retry_counts=json.loads(row["retry_counts_json"]),
            approvals=json.loads(row["approvals_json"]),
            created_at=row["created_at"],
        )

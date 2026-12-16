"""Project-isolated AgentMemoryStore with provenance and untrusted-content protection."""

from __future__ import annotations

import json
from typing import Any

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.core.security import sanitize_mapping
from autospydy.persistence import DatabaseManager


class AgentMemoryStore:
    """Stores scoped agent memory with provenance, timestamps, and secret redaction.

    Untrusted external content (scraped web text, API bodies) is explicitly
    flagged trusted=False so it can never be promoted into system instructions
    or permission overrides.
    """

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def put(
        self,
        project_id: str,
        scope: str,
        key: str,
        value: Any,
        provenance: str = "user",
        trusted: bool = False,
    ) -> str:
        mem_id = new_id("mem")
        sanitized = sanitize_mapping(value)
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO agent_memory (
                    id, project_id, scope, key, value_json, provenance, trusted, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mem_id,
                    project_id,
                    scope,
                    key,
                    json.dumps(sanitized, ensure_ascii=False),
                    provenance,
                    1 if trusted else 0,
                    utc_now_iso(),
                ),
            )
        return mem_id

    def search(
        self, project_id: str, scope: str | None = None, query: str = ""
    ) -> list[dict[str, Any]]:
        clauses = ["project_id=?"]
        params: list[Any] = [project_id]
        if scope:
            clauses.append("scope=?")
            params.append(scope)
        if query:
            clauses.append("(key LIKE ? OR value_json LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        rows = self.db.conn().execute(
            f"SELECT * FROM agent_memory WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT 100",
            params,
        ).fetchall()
        return [
            {
                "id": r["id"],
                "project_id": r["project_id"],
                "scope": r["scope"],
                "key": r["key"],
                "value": json.loads(r["value_json"]),
                "provenance": r["provenance"],
                "trusted": bool(r["trusted"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def delete(self, mem_id: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM agent_memory WHERE id=?", (mem_id,))

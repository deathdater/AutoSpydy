"""Persistent activity scheduler and deduplicated event-trigger engine."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, Field

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.core.security import sanitize_mapping
from autospydy.persistence import DatabaseManager


class ScheduleDefinition(BaseModel):
    schedule_id: str = Field(default_factory=lambda: new_id("sch"))
    name: str
    script_id: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    schedule_type: str = "interval"  # once, interval, daily, weekly, startup
    interval_seconds: int = 3600
    run_at: str = ""
    catch_up_policy: str = "skip_missed"  # skip_missed, run_once_if_missed
    enabled: bool = True
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_status: str = "never_run"
    missed_runs: int = 0


class PersistentScheduler:
    """SQLite-backed scheduler that survives application restarts with explicit catch-up policies."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self._event_dedup: dict[str, float] = {}

    @staticmethod
    def _compute_next_run(
        schedule_type: str, interval_seconds: int, run_at: str = "", base: datetime | None = None
    ) -> str:
        now = base or datetime.now(timezone.utc)
        if schedule_type == "once" and run_at:
            return run_at
        if schedule_type == "daily":
            return (now + timedelta(days=1)).isoformat()
        if schedule_type == "weekly":
            return (now + timedelta(weeks=1)).isoformat()
        if schedule_type == "startup":
            return now.isoformat()
        return (now + timedelta(seconds=max(1, interval_seconds))).isoformat()

    def save(self, sched: ScheduleDefinition) -> ScheduleDefinition:
        now = utc_now_iso()
        if not sched.next_run_at:
            sched.next_run_at = self._compute_next_run(
                sched.schedule_type, sched.interval_seconds, sched.run_at
            )
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO schedules (
                    schedule_id, name, script_id, inputs_json, schedule_type,
                    interval_seconds, run_at, catch_up_policy, enabled,
                    next_run_at, last_run_at, last_status, missed_runs, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(schedule_id) DO UPDATE SET
                    name=excluded.name,
                    script_id=excluded.script_id,
                    inputs_json=excluded.inputs_json,
                    schedule_type=excluded.schedule_type,
                    interval_seconds=excluded.interval_seconds,
                    run_at=excluded.run_at,
                    catch_up_policy=excluded.catch_up_policy,
                    enabled=excluded.enabled,
                    next_run_at=excluded.next_run_at,
                    last_run_at=excluded.last_run_at,
                    last_status=excluded.last_status,
                    missed_runs=excluded.missed_runs,
                    updated_at=excluded.updated_at
                """,
                (
                    sched.schedule_id,
                    sched.name,
                    sched.script_id,
                    json.dumps(sanitize_mapping(sched.inputs), ensure_ascii=False),
                    sched.schedule_type,
                    sched.interval_seconds,
                    sched.run_at,
                    sched.catch_up_policy,
                    1 if sched.enabled else 0,
                    sched.next_run_at,
                    sched.last_run_at,
                    sched.last_status,
                    sched.missed_runs,
                    now,
                    now,
                ),
            )
        return sched

    def list_all(self) -> list[ScheduleDefinition]:
        rows = self.db.conn().execute(
            "SELECT * FROM schedules ORDER BY created_at DESC"
        ).fetchall()
        return [
            ScheduleDefinition(
                schedule_id=r["schedule_id"],
                name=r["name"],
                script_id=r["script_id"],
                inputs=json.loads(r["inputs_json"] or "{}"),
                schedule_type=r["schedule_type"],
                interval_seconds=int(r["interval_seconds"]),
                run_at=r["run_at"],
                catch_up_policy=r["catch_up_policy"],
                enabled=bool(r["enabled"]),
                next_run_at=r["next_run_at"],
                last_run_at=r["last_run_at"],
                last_status=r["last_status"],
                missed_runs=int(r["missed_runs"]),
            )
            for r in rows
        ]

    def get_due(self, now: datetime | None = None) -> list[ScheduleDefinition]:
        """Return enabled schedules due at or before `now`, respecting catch_up_policy."""
        ref = now or datetime.now(timezone.utc)
        due: list[ScheduleDefinition] = []
        for s in self.list_all():
            if not s.enabled or not s.next_run_at:
                continue
            try:
                scheduled_dt = datetime.fromisoformat(s.next_run_at)
            except ValueError:
                continue
            if scheduled_dt <= ref:
                overdue_secs = (ref - scheduled_dt).total_seconds()
                if s.schedule_type == "interval" and s.interval_seconds > 0 and overdue_secs > s.interval_seconds * 2:
                    s.missed_runs += int(overdue_secs // s.interval_seconds)
                    if s.catch_up_policy == "skip_missed":
                        s.next_run_at = self._compute_next_run(
                            s.schedule_type, s.interval_seconds, base=ref
                        )
                        self.save(s)
                        continue
                due.append(s)
        return due

    def mark_executed(self, schedule_id: str, status: str) -> None:
        all_s = {s.schedule_id: s for s in self.list_all()}
        s = all_s.get(schedule_id)
        if not s:
            return
        now = datetime.now(timezone.utc)
        s.last_run_at = now.isoformat()
        s.last_status = status
        if s.schedule_type == "once":
            s.enabled = False
            s.next_run_at = None
        else:
            s.next_run_at = self._compute_next_run(
                s.schedule_type, s.interval_seconds, base=now
            )
        self.save(s)

    def should_trigger_event(self, event_key: str, throttle_seconds: float = 60.0) -> bool:
        """Deduplicate and throttle event-driven triggers to prevent notification floods."""
        now = time.monotonic()
        last = self._event_dedup.get(event_key)
        if last is not None and (now - last) < throttle_seconds:
            return False
        self._event_dedup[event_key] = now
        return True

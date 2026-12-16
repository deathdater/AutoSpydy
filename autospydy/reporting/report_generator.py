"""Evidence-based execution report generator backed by persisted EventJournal and SQLite."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.observability import EventJournal
from autospydy.persistence import DatabaseManager


class ReportGenerator:
    """Generates HTML, JSON, CSV, and optional PDF reports from persisted execution history."""

    def __init__(
        self, db: DatabaseManager, journal: EventJournal, reports_dir: Path
    ) -> None:
        self.db = db
        self.journal = journal
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self, execution_id: str, fmt: str = "html", project_id: str = "default"
    ) -> Path:
        exe_row = self.db.conn().execute(
            "SELECT * FROM executions WHERE id=?", (execution_id,)
        ).fetchone()
        if not exe_row:
            raise ValueError(f"Execution '{execution_id}' not found in persistence store.")

        events = self.journal.list_events(execution_id=execution_id)
        integrity_ok, integrity_msg = self.journal.verify_integrity(execution_id)
        fmt_l = fmt.lower().strip(".")
        out_path = self.reports_dir / f"report_{execution_id}.{fmt_l}"

        if fmt_l == "json":
            payload = {
                "execution_id": execution_id,
                "workflow_id": exe_row["workflow_id"],
                "status": exe_row["status"],
                "duration_ms": exe_row["duration_ms"],
                "integrity": {"valid": integrity_ok, "message": integrity_msg},
                "events": [e.model_dump() for e in events],
            }
            out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        elif fmt_l == "csv":
            with out_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(
                    fh,
                    fieldnames=["timestamp", "event_type", "task_id", "tool", "output_summary", "error_info", "duration_ms"],
                )
                writer.writeheader()
                for e in events:
                    writer.writerow(
                        {
                            "timestamp": e.timestamp,
                            "event_type": e.event_type,
                            "task_id": e.task_id,
                            "tool": e.tool,
                            "output_summary": e.output_summary,
                            "error_info": e.error_info,
                            "duration_ms": e.duration_ms,
                        }
                    )
        elif fmt_l == "html":
            rows_html = "\n".join(
                f"<tr><td>{e.timestamp[:19]}</td><td>{e.event_type}</td><td>{e.task_id or '-'}</td>"
                f"<td>{e.tool or '-'}</td><td>{e.output_summary}</td><td>{e.error_info}</td></tr>"
                for e in events
            )
            doc = (
                "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                f"<title>AutoSpydy Report — {execution_id}</title>"
                "<style>body{font-family:sans-serif;background:#0d1117;color:#e6edf3;padding:24px;}"
                "table{width:100%;border-collapse:collapse;font-size:13px;}"
                "th,td{border:1px solid #30363d;padding:8px;text-align:left;}th{background:#161b22;}</style>"
                "</head><body>"
                f"<h1>AutoSpydy Execution Report — {execution_id}</h1>"
                f"<p>Status: <strong>{exe_row['status']}</strong> | Duration: {exe_row['duration_ms']}ms | "
                f"Audit Chain: {integrity_msg}</p>"
                "<table><thead><tr><th>Time</th><th>Event</th><th>Node</th><th>Tool</th><th>Summary</th><th>Error</th></tr></thead>"
                f"<tbody>{rows_html}</tbody></table></body></html>"
            )
            out_path.write_text(doc, encoding="utf-8")
        else:
            raise ValueError(f"Unsupported report format: {fmt}")

        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO reports (id, project_id, execution_id, report_type, file_path, summary_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("rpt"),
                    project_id,
                    execution_id,
                    fmt_l,
                    str(out_path),
                    json.dumps({"status": exe_row["status"], "events": len(events), "integrity_ok": integrity_ok}),
                    utc_now_iso(),
                ),
            )
        return out_path

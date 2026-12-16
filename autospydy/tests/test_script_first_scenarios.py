"""All 7 mandatory end-to-end scenarios for Script-First AutoSpydy (Section 28)."""

from __future__ import annotations

import socket
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.contracts import ApprovalDecision, AutonomyMode, WorkflowStatus
from autospydy.core.security import PermissionProfile
from autospydy.integrations.communications.service import ConnectionConfig
from autospydy.orchestration.scheduler.scheduler import ScheduleDefinition


class LocalSmtpCaptureServer:
    """Minimal pure-stdlib SMTP server for deterministic local email delivery tests."""

    def __init__(self) -> None:
        self.messages: list[str] = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(5)
        self._running = True
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        self._sock.settimeout(0.2)
        while self._running:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self._handle(conn)

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            conn.sendall(b"220 localhost AutoSpydy-Test-SMTP\r\n")
            buf = b""
            in_data = False
            data_buf: list[bytes] = []
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                if in_data:
                    data_buf.append(chunk)
                    joined = b"".join(data_buf)
                    if b"\r\n.\r\n" in joined:
                        self.messages.append(joined.decode("utf-8", errors="replace"))
                        conn.sendall(b"250 OK message accepted\r\n")
                        in_data = False
                        data_buf.clear()
                    continue
                buf += chunk
                while b"\r\n" in buf:
                    line, buf = buf.split(b"\r\n", 1)
                    cmd = line.decode("utf-8", errors="replace").upper()
                    if cmd.startswith(("EHLO", "HELO")):
                        conn.sendall(b"250-localhost\r\n250 OK\r\n")
                    elif cmd.startswith(("MAIL FROM", "RCPT TO")):
                        conn.sendall(b"250 OK\r\n")
                    elif cmd == "DATA":
                        conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                        in_data = True
                        break
                    elif cmd == "QUIT":
                        conn.sendall(b"221 Bye\r\n")
                        return
                    else:
                        conn.sendall(b"250 OK\r\n")

    def stop(self) -> None:
        self._running = False
        try:
            self._sock.close()
        except OSError:
            pass


def test_scenario_1_zero_config_website_availability(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Scenario 1: Zero-configuration stdlib website availability + persisted HTML report."""
    res = platform_app.runtime.run_sync(
        platform_app.script_runner.run(
            "website.verify_availability",
            inputs={"url": f"{fixture_server.base_url}/qa-portal", "expected_status": 200},
        )
    )
    assert res.success is True
    assert res.outputs["check_avail"]["available"] is True
    assert res.outputs["check_avail"]["status_code"] == 200

    rpt = platform_app.reports.generate(res.execution_id, fmt="html")
    assert rpt.exists() and rpt.stat().st_size > 100


def test_scenario_2_website_monitoring_with_smtp_email_report(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Scenario 2: Configure SMTP, test connection, approve & run Monitor Website & Email Report."""
    smtp = LocalSmtpCaptureServer()
    try:
        conn = platform_app.connections.save(
            ConnectionConfig(
                provider_type="smtp",
                name="Local Test SMTP",
                config={"host": "127.0.0.1", "port": smtp.port, "sender": "alerts@autospydy.local", "use_tls": False},
            )
        )
        ok, msg = platform_app.connections.test_connection(conn.connection_id)
        assert ok is True

        seen_preview = []

        def _approve(req):
            seen_preview.append(req)
            return ApprovalDecision(approval_id=req.approval_id, approved=True, scope="once")

        platform_app.approvals.auto_handler = _approve
        res = platform_app.runtime.run_sync(
            platform_app.script_runner.run(
                "composite.website_monitor_email",
                inputs={
                    "url": f"{fixture_server.base_url}/qa-portal",
                    "recipient": "qa-team@example.test",
                    "subject": "Website Health Digest",
                },
                profile=PermissionProfile(autonomy_mode=AutonomyMode.APPROVE_WORKFLOW),
            )
        )
        assert res.success is True
        assert len(seen_preview) == 1  # Approval preview shown before sending
        assert len(smtp.messages) == 1
        assert "Website Health Digest" in smtp.messages[0]
        assert "attachment" in smtp.messages[0].lower()

        history = platform_app.notifications.list_history()
        assert len(history) == 1
        assert history[0]["submission_status"] == "accepted"
        assert history[0]["delivery_status"] == "accepted_by_smtp"
    finally:
        smtp.stop()


def test_scenario_3_api_smoke_test_with_official_whatsapp_alert(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Scenario 3: Configure Official WhatsApp Cloud API, approve & send template notification."""
    platform_app.credentials.set_secret("wa_token_ref", "meta_secret_token_xyz")
    conn = platform_app.connections.save(
        ConnectionConfig(
            provider_type="whatsapp_cloud",
            name="Official WhatsApp Business",
            config={
                "api_base": fixture_server.base_url,
                "api_version": "v20.0",
                "phone_number_id": "123456789",
            },
            credential_ref="wa_token_ref",
        )
    )
    ok, _ = platform_app.connections.test_connection(conn.connection_id)
    assert ok is True

    platform_app.approvals.auto_handler = lambda r: ApprovalDecision(
        approval_id=r.approval_id, approved=True, scope="once"
    )
    res = platform_app.runtime.run_sync(
        platform_app.script_runner.run(
            "composite.api_smoke_whatsapp",
            inputs={
                "url": f"{fixture_server.base_url}/api/health",
                "recipient_phone": "+15551234567",
                "template_name": "api_smoke_summary",
            },
            profile=PermissionProfile(autonomy_mode=AutonomyMode.APPROVE_WORKFLOW),
        )
    )
    assert res.success is True
    assert len(fixture_server.whatsapp_messages) == 1
    sent = fixture_server.whatsapp_messages[0]
    assert sent["payload"]["messaging_product"] == "whatsapp"
    assert sent["payload"]["type"] == "template"
    assert sent["payload"]["template"]["name"] == "api_smoke_summary"
    assert "Bearer meta_secret_token_xyz" in sent["auth"]

    history = platform_app.notifications.list_history()
    assert history[0]["provider_message_id"].startswith("wamid.test_")
    assert history[0]["delivery_status"] == "submitted_to_meta"


def test_scenario_4_persistent_schedule_survives_restart(tmp_path: Path) -> None:
    """Scenario 4: Schedule persists in SQLite across application restarts and tracks execution."""
    ws = tmp_path / "restart_ws"
    root = Path(__file__).resolve().parent.parent.parent
    app1 = AutoSpydyApplication(root_dir=root, workspace_dir=ws, start_runtime=False)
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    sched = app1.scheduler.save(
        ScheduleDefinition(
            name="Daily Website Digest",
            script_id="website.verify_availability",
            inputs={"url": "http://127.0.0.1:8765/qa-portal"},
            schedule_type="daily",
            next_run_at=past,
        )
    )
    app1.shutdown()

    # Simulate fresh application restart on the same workspace
    app2 = AutoSpydyApplication(root_dir=root, workspace_dir=ws, start_runtime=False)
    try:
        reloaded = app2.scheduler.list_all()
        assert len(reloaded) == 1
        assert reloaded[0].schedule_id == sched.schedule_id
        due = app2.scheduler.get_due()
        assert len(due) == 1
        app2.scheduler.mark_executed(sched.schedule_id, "COMPLETED")
        updated = app2.scheduler.list_all()[0]
        assert updated.last_status == "COMPLETED"
        assert updated.next_run_at is not None and updated.next_run_at > past
    finally:
        app2.shutdown()


def test_scenario_5_and_7_dedup_approval_rejection_and_rate_limit(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Scenario 5 & 7: Idempotency prevents duplicate sends; rejected approval blocks; rate limit & throttling hold."""
    smtp = LocalSmtpCaptureServer()
    try:
        platform_app.connections.save(
            ConnectionConfig(
                provider_type="smtp",
                name="Local SMTP",
                config={"host": "127.0.0.1", "port": smtp.port, "sender": "bot@local", "use_tls": False},
            )
        )
        # Idempotent retry does not send duplicate email
        r1 = platform_app.notifications.send_email(
            "a@example.test", "Alert", "Body", idempotency_key="alert_key_001"
        )
        r2 = platform_app.notifications.send_email(
            "a@example.test", "Alert", "Body", idempotency_key="alert_key_001"
        )
        assert r1["submission_status"] == "accepted"
        assert r2["deduplicated"] is True
        assert len(smtp.messages) == 1

        # Missing / rejected approval blocks email script
        platform_app.approvals.auto_handler = lambda req: ApprovalDecision(
            approval_id=req.approval_id, approved=False, scope="reject", comment="Not approved"
        )
        blocked = platform_app.runtime.run_sync(
            platform_app.script_runner.run(
                "email.send_report",
                inputs={"recipient": "b@example.test", "subject": "Blocked", "body": "Nope"},
                profile=PermissionProfile(autonomy_mode=AutonomyMode.APPROVE_WORKFLOW),
            )
        )
        assert blocked.success is False
        assert len(smtp.messages) == 1

        # Event trigger throttling prevents repeated floods
        assert platform_app.scheduler.should_trigger_event("site_down:qa", throttle_seconds=60.0) is True
        assert platform_app.scheduler.should_trigger_event("site_down:qa", throttle_seconds=60.0) is False

        # Rate limit enforcement
        platform_app.notifications.max_per_minute = 2
        platform_app.notifications._rate_buckets.clear()
        platform_app.notifications.send_email("r@example.test", "1", "Body")
        platform_app.notifications.send_email("r@example.test", "2", "Body")
        with pytest.raises(RuntimeError, match="Rate limit exceeded"):
            platform_app.notifications.send_email("r@example.test", "3", "Body")
    finally:
        smtp.stop()


def test_scenario_6_notification_failure_isolation_partial_success(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Scenario 6: Successful website check + failed SMTP -> PARTIAL_SUCCESS preserving website success."""
    # Point SMTP to an unreachable port so email step fails
    platform_app.connections.save(
        ConnectionConfig(
            provider_type="smtp",
            name="Broken SMTP",
            config={"host": "127.0.0.1", "port": 1, "sender": "bot@local", "use_tls": False},
        )
    )
    platform_app.approvals.auto_handler = lambda r: ApprovalDecision(
        approval_id=r.approval_id, approved=True, scope="once"
    )
    res = platform_app.runtime.run_sync(
        platform_app.script_runner.run(
            "composite.website_monitor_email",
            inputs={
                "url": f"{fixture_server.base_url}/qa-portal",
                "recipient": "ops@example.test",
                "subject": "Health Report",
            },
            profile=PermissionProfile(autonomy_mode=AutonomyMode.APPROVE_WORKFLOW),
        )
    )
    assert res.status == WorkflowStatus.PARTIAL_SUCCESS.value
    # Primary website check remained successful!
    assert res.outputs["check_site"]["available"] is True
    assert res.outputs["check_site"]["status_code"] == 200
    # Email step recorded as FAILED independently
    assert res.outputs["email_report"]["status"] == "FAILED"

    rpt = platform_app.reports.generate(res.execution_id, fmt="html")
    html = rpt.read_text(encoding="utf-8")
    assert "PARTIAL_SUCCESS" in html

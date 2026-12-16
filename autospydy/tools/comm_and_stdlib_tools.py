"""Zero-dependency stdlib baseline tools, report builder tool, and communication tools."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from autospydy.core.contracts import RiskLevel, SideEffectType, ToolDefinition, new_id, utc_now_iso
from autospydy.integrations.communications.service import NotificationService
from autospydy.tools.registry.tool_registry import ToolRegistry


def register_comm_and_stdlib_tools(
    registry: ToolRegistry,
    notifications: NotificationService,
    reports_dir: Path,
) -> None:
    """Register pure-stdlib baseline tools and approval-gated Email/WhatsApp/Webhook tools."""

    # 1. Zero-dependency Website Availability Checker (pure Python stdlib urllib.request)
    def _stdlib_availability(inputs: dict[str, Any]) -> dict[str, Any]:
        url = str(inputs["url"]).strip()
        timeout = float(inputs.get("timeout_seconds", 10.0))
        expected_status = int(inputs.get("expected_status", 200))
        t0 = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": "AutoSpydy/2.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(resp.getcode() or 200)
                final_url = resp.geturl()
                body_bytes = resp.read(2048)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            final_url = url
            body_bytes = b""
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        if status != expected_status:
            raise AssertionError(
                f"Website availability check failed for '{url}': expected HTTP {expected_status}, got {status}"
            )
        return {
            "url": url,
            "final_url": final_url,
            "status_code": status,
            "available": True,
            "elapsed_ms": elapsed_ms,
            "content_bytes_sampled": len(body_bytes),
            "checked_at": utc_now_iso(),
        }

    registry.register(
        ToolDefinition(
            tool_id="stdlib.website_availability",
            name="Verify Website Availability (Stdlib)",
            description="Check website reachability, HTTP status, and response timing using Python standard library (zero optional deps).",
            provider="sqlite_storage",
            category="monitoring",
            input_schema={"type": "object", "required": ["url"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _stdlib_availability,
    )

    # 2. Inline HTML/JSON Summary Report Generator Tool (for composite workflows)
    def _generate_summary_report(inputs: dict[str, Any]) -> dict[str, Any]:
        title = str(inputs.get("title", "AutoSpydy Activity Report"))
        data = inputs.get("data", {})
        fmt = str(inputs.get("format", "html")).lower()
        reports_dir.mkdir(parents=True, exist_ok=True)
        rid = new_id("rep")
        if fmt == "json":
            path = reports_dir / f"{rid}.json"
            path.write_text(
                json.dumps({"title": title, "generated_at": utc_now_iso(), "data": data}, indent=2, default=str),
                encoding="utf-8",
            )
        else:
            path = reports_dir / f"{rid}.html"
            pretty = json.dumps(data, indent=2, default=str)
            html = (
                "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                f"<title>{title}</title>"
                "<style>body{font-family:sans-serif;background:#0d1117;color:#e6edf3;padding:24px;}"
                "pre{background:#161b22;padding:14px;border-radius:8px;overflow:auto;}</style>"
                f"</head><body><h1>{title}</h1><p>Generated: {utc_now_iso()}</p>"
                f"<pre>{pretty}</pre></body></html>"
            )
            path.write_text(html, encoding="utf-8")
        return {"report_path": str(path), "format": fmt, "title": title}

    registry.register(
        ToolDefinition(
            tool_id="report.generate_summary",
            name="Generate Activity Report (HTML/JSON)",
            description="Generate a structured HTML or JSON report file from activity outputs.",
            provider="sqlite_storage",
            category="reporting",
            input_schema={"type": "object"},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.IDEMPOTENT,
        ),
        _generate_summary_report,
    )

    # 3. Email Send Tool (SMTP — approval-gated external side effect)
    def _email_send(inputs: dict[str, Any]) -> dict[str, Any]:
        att_raw = inputs.get("attachments") or []
        if isinstance(att_raw, str):
            att_list = [att_raw] if att_raw.strip() else []
        else:
            att_list = list(att_raw)
        if inputs.get("attachment"):
            att_list.append(str(inputs["attachment"]))
        return notifications.send_email(
            recipient=str(inputs["recipient"]),
            subject=str(inputs.get("subject", "AutoSpydy Report")),
            body=str(inputs.get("body", "")),
            html_body=str(inputs.get("html_body", "")),
            attachments=att_list,
            connection_id=inputs.get("connection_id"),
            execution_id=str(inputs.get("execution_id", "workflow")),
            idempotency_key=str(inputs.get("idempotency_key", "")),
            draft_only=bool(inputs.get("draft_only", False)),
        )

    registry.register(
        ToolDefinition(
            tool_id="email.send",
            name="Send Email (SMTP)",
            description="Send a plain-text or HTML email with optional report attachments via configured SMTP connection.",
            provider="smtp",
            category="email",
            input_schema={"type": "object", "required": ["recipient", "subject"]},
            risk_level=RiskLevel.HIGH,
            side_effect=SideEffectType.NON_IDEMPOTENT,
        ),
        _email_send,
    )

    # 4. Official WhatsApp Business Cloud API Tool (approval-gated external side effect)
    async def _whatsapp_send(inputs: dict[str, Any]) -> dict[str, Any]:
        return await notifications.send_whatsapp(
            recipient_phone=str(inputs["recipient_phone"]),
            message_text=str(inputs.get("message_text", "")),
            template_name=str(inputs.get("template_name", "")),
            language_code=str(inputs.get("language_code", "en_US")),
            template_params=inputs.get("template_params"),
            connection_id=inputs.get("connection_id"),
            execution_id=str(inputs.get("execution_id", "workflow")),
            idempotency_key=str(inputs.get("idempotency_key", "")),
            draft_only=bool(inputs.get("draft_only", False)),
        )

    registry.register(
        ToolDefinition(
            tool_id="whatsapp.send",
            name="Send WhatsApp Message (Official Cloud API)",
            description="Send an approved template or text notification via the official WhatsApp Business Cloud API.",
            provider="whatsapp_cloud",
            category="whatsapp",
            input_schema={"type": "object", "required": ["recipient_phone"]},
            risk_level=RiskLevel.HIGH,
            side_effect=SideEffectType.NON_IDEMPOTENT,
        ),
        _whatsapp_send,
    )

    # 5. Generic Webhook / Slack / Teams Notification Tool
    async def _webhook_send(inputs: dict[str, Any]) -> dict[str, Any]:
        return await notifications.send_webhook(
            url=str(inputs["url"]),
            payload=dict(inputs.get("payload") or {"text": str(inputs.get("message", "AutoSpydy notification"))}),
            channel=str(inputs.get("channel", "webhook")),
            execution_id=str(inputs.get("execution_id", "workflow")),
            idempotency_key=str(inputs.get("idempotency_key", "")),
        )

    registry.register(
        ToolDefinition(
            tool_id="notify.webhook",
            name="Send Webhook / Slack / Teams Notification",
            description="POST a structured notification event to a configured webhook URL.",
            provider="httpx_api",
            category="notifications",
            input_schema={"type": "object", "required": ["url"]},
            risk_level=RiskLevel.MEDIUM,
            side_effect=SideEffectType.NON_IDEMPOTENT,
        ),
        _webhook_send,
    )

"""First-class Email (SMTP), Official WhatsApp Cloud API, Webhook/Desktop, and ConnectionManager."""

from __future__ import annotations

import json
import mimetypes
import re
import smtplib
import time
from collections import deque
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.core.security import CredentialManager, PermissionEngine, sanitize_mapping
from autospydy.observability import EventJournal
from autospydy.persistence import DatabaseManager

_E164_RE = re.compile(r"^\+?[1-9]\d{7,14}$")
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB safeguard


class ConnectionConfig(BaseModel):
    connection_id: str = Field(default_factory=lambda: new_id("con"))
    provider_type: str  # smtp, whatsapp_cloud, webhook, slack, teams, telegram
    name: str
    config: dict[str, Any] = Field(default_factory=dict)
    credential_ref: str = ""
    status: str = "untested"  # untested, healthy, error
    last_health_check: str | None = None
    last_used_at: str | None = None


class ConnectionManager:
    """Persists and health-checks external communication & integration connections."""

    def __init__(self, db: DatabaseManager, credentials: CredentialManager) -> None:
        self.db = db
        self.credentials = credentials

    def save(self, conn: ConnectionConfig) -> ConnectionConfig:
        now = utc_now_iso()
        safe_cfg = sanitize_mapping(conn.config)
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO connections (
                    connection_id, provider_type, name, config_json, credential_ref,
                    status, last_health_check, last_used_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(connection_id) DO UPDATE SET
                    provider_type=excluded.provider_type,
                    name=excluded.name,
                    config_json=excluded.config_json,
                    credential_ref=excluded.credential_ref,
                    status=excluded.status,
                    last_health_check=excluded.last_health_check,
                    last_used_at=excluded.last_used_at,
                    updated_at=excluded.updated_at
                """,
                (
                    conn.connection_id,
                    conn.provider_type,
                    conn.name,
                    json.dumps(safe_cfg, ensure_ascii=False),
                    conn.credential_ref,
                    conn.status,
                    conn.last_health_check,
                    conn.last_used_at,
                    now,
                    now,
                ),
            )
        return conn

    def get(self, connection_id: str) -> ConnectionConfig | None:
        row = self.db.conn().execute(
            "SELECT * FROM connections WHERE connection_id=?", (connection_id,)
        ).fetchone()
        return self._row_to_conn(row) if row else None

    def get_by_type(self, provider_type: str) -> ConnectionConfig | None:
        row = self.db.conn().execute(
            "SELECT * FROM connections WHERE provider_type=? ORDER BY updated_at DESC LIMIT 1",
            (provider_type,),
        ).fetchone()
        return self._row_to_conn(row) if row else None

    def list_all(self) -> list[ConnectionConfig]:
        rows = self.db.conn().execute(
            "SELECT * FROM connections ORDER BY updated_at DESC"
        ).fetchall()
        return [self._row_to_conn(r) for r in rows]

    def test_connection(self, connection_id: str) -> tuple[bool, str]:
        conn = self.get(connection_id)
        if not conn:
            return False, f"Connection '{connection_id}' not found."
        ok, msg = False, ""
        try:
            if conn.provider_type == "smtp":
                host = str(conn.config.get("host", "127.0.0.1"))
                port = int(conn.config.get("port", 587))
                use_tls = bool(conn.config.get("use_tls", False))
                with smtplib.SMTP(host, port, timeout=5.0) as server:
                    server.ehlo()
                    if use_tls:
                        server.starttls()
                        server.ehlo()
                    user = str(conn.config.get("username", ""))
                    if user and conn.credential_ref:
                        pwd = self.credentials.get_secret(conn.credential_ref) or ""
                        server.login(user, pwd)
                ok, msg = True, f"SMTP reachable at {host}:{port}"
            elif conn.provider_type == "whatsapp_cloud":
                phone_id = str(conn.config.get("phone_number_id", ""))
                token = self.credentials.get_secret(conn.credential_ref) if conn.credential_ref else ""
                if not phone_id or not token:
                    ok, msg = False, "Missing phone_number_id or credential_ref token."
                else:
                    ok, msg = True, f"WhatsApp Cloud API configured (phone_number_id={phone_id})"
            elif conn.provider_type in ("webhook", "slack", "teams", "telegram"):
                url = str(conn.config.get("url", ""))
                ok = url.startswith(("http://", "https://"))
                msg = f"Webhook URL valid: {url}" if ok else "Invalid webhook URL."
            else:
                ok, msg = True, f"Provider '{conn.provider_type}' configured."
        except Exception as exc:
            ok, msg = False, f"Connection test failed: {exc}"

        conn.status = "healthy" if ok else "error"
        conn.last_health_check = utc_now_iso()
        self.save(conn)
        return ok, msg

    @staticmethod
    def _row_to_conn(row: Any) -> ConnectionConfig:
        return ConnectionConfig(
            connection_id=row["connection_id"],
            provider_type=row["provider_type"],
            name=row["name"],
            config=json.loads(row["config_json"] or "{}"),
            credential_ref=row["credential_ref"],
            status=row["status"],
            last_health_check=row["last_health_check"],
            last_used_at=row["last_used_at"],
        )


class NotificationService:
    """Unified auditable communication service with deduplication, rate limits, and history."""

    def __init__(
        self,
        db: DatabaseManager,
        connections: ConnectionManager,
        credentials: CredentialManager,
        journal: EventJournal,
        workspace_dir: Path,
        max_per_minute: int = 20,
    ) -> None:
        self.db = db
        self.connections = connections
        self.credentials = credentials
        self.journal = journal
        self.workspace_dir = Path(workspace_dir)
        self.max_per_minute = max(1, max_per_minute)
        self._rate_buckets: dict[str, deque[float]] = {}

    def _check_rate_limit(self, provider: str) -> None:
        now = time.monotonic()
        bucket = self._rate_buckets.setdefault(provider, deque())
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= self.max_per_minute:
            raise RuntimeError(
                f"Rate limit exceeded for provider '{provider}' ({self.max_per_minute}/min)."
            )
        bucket.append(now)

    def _is_duplicate(self, idempotency_key: str) -> dict[str, Any] | None:
        if not idempotency_key:
            return None
        row = self.db.conn().execute(
            "SELECT * FROM communication_history WHERE idempotency_key=? AND submission_status IN ('accepted', 'submitted') LIMIT 1",
            (idempotency_key,),
        ).fetchone()
        if not row:
            return None
        return {
            "deduplicated": True,
            "previous_id": row["id"],
            "channel": row["channel"],
            "submission_status": "deduplicated",
            "delivery_status": row["delivery_status"],
            "provider_message_id": row["provider_message_id"],
        }

    def _record_history(
        self,
        execution_id: str,
        channel: str,
        provider: str,
        recipient: str,
        subject_or_template: str,
        attachments: list[str],
        submission_status: str,
        delivery_status: str,
        provider_message_id: str = "",
        idempotency_key: str = "",
        error_details: str = "",
    ) -> str:
        rec_id = new_id("msg")
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO communication_history (
                    id, execution_id, channel, provider, recipient, subject_or_template,
                    attachments_json, submission_status, delivery_status,
                    provider_message_id, idempotency_key, error_details, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec_id,
                    execution_id,
                    channel,
                    provider,
                    recipient,
                    subject_or_template,
                    json.dumps(attachments),
                    submission_status,
                    delivery_status,
                    provider_message_id,
                    idempotency_key,
                    error_details,
                    utc_now_iso(),
                ),
            )
        return rec_id

    def list_history(self, execution_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if execution_id:
            rows = self.db.conn().execute(
                "SELECT * FROM communication_history WHERE execution_id=? ORDER BY created_at DESC LIMIT ?",
                (execution_id, limit),
            ).fetchall()
        else:
            rows = self.db.conn().execute(
                "SELECT * FROM communication_history ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Email via SMTP (Python stdlib smtplib) ---
    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        html_body: str = "",
        attachments: list[str] | None = None,
        connection_id: str | None = None,
        execution_id: str = "direct",
        idempotency_key: str = "",
        draft_only: bool = False,
    ) -> dict[str, Any]:
        """Send plain-text or HTML email with optional attachments via configured SMTP connection."""
        dup = self._is_duplicate(idempotency_key)
        if dup:
            return dup

        att_list = [a for a in (attachments or []) if a]
        if draft_only:
            rec_id = self._record_history(
                execution_id, "email", "smtp", recipient, subject, att_list, "draft", "not_sent", idempotency_key=idempotency_key
            )
            return {
                "record_id": rec_id,
                "submission_status": "draft",
                "delivery_status": "not_sent",
                "recipient": recipient,
                "subject": subject,
                "attachments": att_list,
            }

        self._check_rate_limit("smtp")
        conn = (
            self.connections.get(connection_id)
            if connection_id
            else self.connections.get_by_type("smtp")
        )
        if not conn:
            self._record_history(
                execution_id, "email", "smtp", recipient, subject, att_list, "failed", "not_configured",
                idempotency_key=idempotency_key, error_details="No SMTP connection configured.",
            )
            raise RuntimeError("No SMTP email connection configured. Configure SMTP in Connections first.")

        host = str(conn.config.get("host", "127.0.0.1"))
        port = int(conn.config.get("port", 587))
        sender = str(conn.config.get("sender", "autospydy@localhost"))
        use_tls = bool(conn.config.get("use_tls", False))

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.set_content(body or "See attached AutoSpydy execution report.")
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        attached_names: list[str] = []
        for raw_path in att_list:
            p = Path(raw_path)
            if not p.is_absolute():
                p = self.workspace_dir / p
            safe_p = PermissionEngine.validate_safe_path(self.workspace_dir, p)
            if not safe_p.exists():
                continue
            if safe_p.stat().st_size > MAX_ATTACHMENT_BYTES:
                raise ValueError(f"Attachment '{safe_p.name}' exceeds 10 MB limit.")
            ctype, _ = mimetypes.guess_type(str(safe_p))
            maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
            msg.add_attachment(
                safe_p.read_bytes(), maintype=maintype, subtype=subtype, filename=safe_p.name
            )
            attached_names.append(safe_p.name)

        try:
            with smtplib.SMTP(host, port, timeout=10.0) as server:
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()
                user = str(conn.config.get("username", ""))
                if user and conn.credential_ref:
                    pwd = self.credentials.get_secret(conn.credential_ref) or ""
                    server.login(user, pwd)
                server.send_message(msg)
            rec_id = self._record_history(
                execution_id=execution_id,
                channel="email",
                provider=f"smtp:{host}:{port}",
                recipient=recipient,
                subject_or_template=subject,
                attachments=attached_names,
                submission_status="accepted",
                delivery_status="accepted_by_smtp",  # honest status: SMTP accepted, not end-to-end confirmed
                idempotency_key=idempotency_key,
            )
            return {
                "record_id": rec_id,
                "channel": "email",
                "recipient": recipient,
                "subject": subject,
                "attachments": attached_names,
                "submission_status": "accepted",
                "delivery_status": "accepted_by_smtp",
            }
        except Exception as exc:
            self._record_history(
                execution_id=execution_id,
                channel="email",
                provider=f"smtp:{host}:{port}",
                recipient=recipient,
                subject_or_template=subject,
                attachments=attached_names,
                submission_status="failed",
                delivery_status="failed",
                idempotency_key=idempotency_key,
                error_details=str(exc),
            )
            raise

    # --- Official WhatsApp Business Cloud API ---
    async def send_whatsapp(
        self,
        recipient_phone: str,
        message_text: str = "",
        template_name: str = "",
        language_code: str = "en_US",
        template_params: list[str] | None = None,
        connection_id: str | None = None,
        execution_id: str = "direct",
        idempotency_key: str = "",
        draft_only: bool = False,
    ) -> dict[str, Any]:
        """Send an official WhatsApp Business Cloud API template or text message."""
        dup = self._is_duplicate(idempotency_key)
        if dup:
            return dup

        cleaned_phone = recipient_phone.strip().replace(" ", "").replace("-", "")
        if not _E164_RE.match(cleaned_phone):
            raise ValueError(
                f"Invalid WhatsApp recipient phone number '{recipient_phone}'. Expected E.164 format (e.g. +15551234567)."
            )

        label = f"template:{template_name}" if template_name else "text"
        if draft_only:
            rec_id = self._record_history(
                execution_id, "whatsapp", "whatsapp_cloud", cleaned_phone, label, [], "draft", "not_sent", idempotency_key=idempotency_key
            )
            return {"record_id": rec_id, "submission_status": "draft", "recipient": cleaned_phone, "mode": label}

        self._check_rate_limit("whatsapp_cloud")
        conn = (
            self.connections.get(connection_id)
            if connection_id
            else self.connections.get_by_type("whatsapp_cloud")
        )
        if not conn:
            raise RuntimeError("No official WhatsApp Business Cloud API connection configured.")

        api_base = str(conn.config.get("api_base", "https://graph.facebook.com")).rstrip("/")
        api_version = str(conn.config.get("api_version", "v20.0"))
        phone_number_id = str(conn.config.get("phone_number_id", ""))
        token = self.credentials.get_secret(conn.credential_ref) if conn.credential_ref else ""
        if not phone_number_id or not token:
            raise RuntimeError("WhatsApp connection is missing phone_number_id or credential_ref token.")

        if template_name:
            components = []
            if template_params:
                components.append(
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": str(p)} for p in template_params],
                    }
                )
            payload: dict[str, Any] = {
                "messaging_product": "whatsapp",
                "to": cleaned_phone.lstrip("+"),
                "type": "template",
                "template": {
                    "name": template_name,
                    "language": {"code": language_code},
                    "components": components,
                },
            }
        else:
            payload = {
                "messaging_product": "whatsapp",
                "to": cleaned_phone.lstrip("+"),
                "type": "text",
                "text": {"body": message_text[:4096]},
            }

        endpoint = f"{api_base}/{api_version}/{phone_number_id}/messages"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
            msg_id = str(((data.get("messages") or [{}])[0]).get("id", ""))
            rec_id = self._record_history(
                execution_id=execution_id,
                channel="whatsapp",
                provider="whatsapp_cloud",
                recipient=cleaned_phone,
                subject_or_template=label,
                attachments=[],
                submission_status="submitted",
                delivery_status="submitted_to_meta",  # honest: distinct from recipient read/delivery webhook
                provider_message_id=msg_id,
                idempotency_key=idempotency_key,
            )
            return {
                "record_id": rec_id,
                "channel": "whatsapp",
                "recipient": cleaned_phone,
                "mode": label,
                "provider_message_id": msg_id,
                "submission_status": "submitted",
                "delivery_status": "submitted_to_meta",
            }
        except Exception as exc:
            self._record_history(
                execution_id=execution_id,
                channel="whatsapp",
                provider="whatsapp_cloud",
                recipient=cleaned_phone,
                subject_or_template=label,
                attachments=[],
                submission_status="failed",
                delivery_status="failed",
                idempotency_key=idempotency_key,
                error_details=str(exc),
            )
            raise

    # --- Generic Webhook / Slack / Teams / Telegram ---
    async def send_webhook(
        self,
        url: str,
        payload: dict[str, Any],
        channel: str = "webhook",
        execution_id: str = "direct",
        idempotency_key: str = "",
    ) -> dict[str, Any]:
        dup = self._is_duplicate(idempotency_key)
        if dup:
            return dup
        self._check_rate_limit(channel)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        rec_id = self._record_history(
            execution_id=execution_id,
            channel=channel,
            provider=channel,
            recipient=url,
            subject_or_template="webhook_event",
            attachments=[],
            submission_status="accepted",
            delivery_status=f"http_{resp.status_code}",
            idempotency_key=idempotency_key,
        )
        return {"record_id": rec_id, "status_code": resp.status_code, "submission_status": "accepted"}

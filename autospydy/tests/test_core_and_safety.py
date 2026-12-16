"""Unit & safety tests: CapabilityRegistry, DAG validation, permissions, offline mode, redaction, journal."""

from __future__ import annotations

import pytest

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.contracts import (
    ApprovalRequest,
    CapabilityType,
    ModelRequest,
    PluginManifest,
    RiskLevel,
)
from autospydy.core.security import MASK, PermissionProfile
from autospydy.models.providers.providers import OpenAICompatibleProvider
from autospydy.orchestration import WorkflowDefinition, WorkflowEdge, WorkflowNode
from autospydy.tools.registry.tool_registry import ToolPermissionError


def test_capability_registry_lazy_discovery_and_install_confirmation(
    platform_app: AutoSpydyApplication,
) -> None:
    caps = platform_app.capabilities
    assert caps.get("sqlite_storage").available is True
    assert caps.get("httpx_api").available is True
    assert caps.get("rule_planner").available is True
    assert caps.get("native_agent").available is True

    preview = caps.preview_install("browser_playwright") if caps.get("browser_playwright") else caps.preview_install("playwright_browser")
    assert "playwright" in preview["command"]
    with pytest.raises(PermissionError, match="confirmation"):
        caps.install_provider("playwright_browser", confirmed=False)


def test_dag_validation_cycles_and_secret_hygiene(platform_app: AutoSpydyApplication) -> None:
    cyclic = WorkflowDefinition(
        name="Cyclic",
        nodes=[
            WorkflowNode(node_id="a", node_type="start", name="A", depends_on=["b"]),
            WorkflowNode(node_id="b", node_type="end", name="B", depends_on=["a"]),
        ],
    )
    rep = platform_app.workflow_engine.validator.validate(cyclic)
    assert rep.valid is False
    assert any("Cycle" in i.message for i in rep.issues)

    secret_leak = WorkflowDefinition(
        name="Leak",
        nodes=[
            WorkflowNode(
                node_id="n1",
                node_type="api",
                name="Bad",
                tool_id="api.request",
                inputs={"url": "http://127.0.0.1/x", "api_key": "sk-plaintext-12345"},
            )
        ],
    )
    rep2 = platform_app.workflow_engine.validator.validate(secret_leak)
    assert rep2.valid is False
    assert any("Plaintext secret" in i.message for i in rep2.issues)


def test_safety_disabled_tools_offline_mode_timeout_and_plugins(
    platform_app: AutoSpydyApplication,
) -> None:
    profile = PermissionProfile()

    # Disabled shell tool must be blocked
    with pytest.raises(ToolPermissionError):
        platform_app.runtime.run_sync(
            platform_app.tools.invoke("shell.exec", {"cmd": "ls"}, profile=profile)
        )

    # Approval timeout must NEVER be treated as consent
    req = ApprovalRequest(
        execution_id="exe_timeout",
        proposed_action="api.request",
        reason="Delete test",
        target="http://127.0.0.1/api/orders/1",
        risk_level=RiskLevel.HIGH,
    )
    dec = platform_app.runtime.run_sync(
        platform_app.approvals.request_approval(req, timeout_seconds=0.05)
    )
    assert dec.approved is False
    assert "timeout" in dec.comment.lower()

    # Strict offline mode blocks external remote model calls
    platform_app.set_offline_mode(True)
    remote = OpenAICompatibleProvider(
        base_url="https://api.openai.com/v1", config=platform_app.config
    )
    with pytest.raises(PermissionError, match="Offline Mode"):
        platform_app.runtime.run_sync(
            remote.generate(ModelRequest(messages=[{"role": "user", "content": "hi"}]))
        )

    # Plugin manifest requires explicit permission approval before activation
    manifest = PluginManifest(
        plugin_id="custom_notifier",
        name="Custom Notifier",
        version="1.0.0",
        entry_point="notifier:register",
        capabilities=[CapabilityType.API],
        requested_permissions=["network:webhook"],
    )
    platform_app.plugins.register_manifest(manifest)
    with pytest.raises(PermissionError):
        platform_app.plugins.enable("custom_notifier", permissions_approved=False)
    platform_app.plugins.enable("custom_notifier", permissions_approved=True)
    assert platform_app.plugins.is_enabled("custom_notifier") is True


def test_event_journal_redaction_and_tamper_detection(
    platform_app: AutoSpydyApplication,
) -> None:
    ev = platform_app.journal.append(
        execution_id="exe_audit_1",
        event_type="tool_invoked",
        tool="api.request",
        input_metadata={"url": "http://127.0.0.1/x", "authorization": "Bearer supersecret999"},
    )
    assert ev.input_metadata["authorization"] == MASK

    ok, msg = platform_app.journal.verify_integrity("exe_audit_1")
    assert ok is True

    # Simulate database tampering and verify integrity check catches it
    with platform_app.db.transaction() as c:
        c.execute(
            "UPDATE event_journal SET output_summary='TAMPERED' WHERE event_id=?",
            (ev.event_id,),
        )
    ok2, msg2 = platform_app.journal.verify_integrity("exe_audit_1")
    assert ok2 is False
    assert "Tampered" in msg2

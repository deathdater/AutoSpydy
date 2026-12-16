"""Integration & agent evaluation tests covering Examples A–E, OpenAPI, MCP, and parallel branches."""

from __future__ import annotations

from pathlib import Path

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.contracts import (
    AgentDefinition,
    ApprovalDecision,
    ApprovalRequest,
    AutonomyMode,
    RiskLevel,
    SideEffectType,
    WorkflowStatus,
)
from autospydy.core.security import PermissionProfile
from autospydy.integrations.mcp.client import McpServerConfig
from autospydy.orchestration import RetryPolicy, WorkflowDefinition, WorkflowEdge, WorkflowNode


def test_example_a_browser_api_combined_and_csv_report(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Example A: Playwright extracts failed test IDs -> chains API calls -> validates schema -> exports CSV."""
    schema = {
        "type": "object",
        "required": ["id", "status", "error"],
        "properties": {"id": {"type": "string"}, "status": {"type": "string"}},
    }
    wf = WorkflowDefinition(
        name="Example A: Browser + API Failed Tests Report",
        nodes=[
            WorkflowNode(
                node_id="extract_portal",
                node_type="browser",
                name="Extract Failed Test IDs",
                tool_id="browser.extract",
                inputs={
                    "url": f"{fixture_server.base_url}/qa-portal",
                    "selector": ".test-case.failed .test-id",
                    "headless": True,
                },
            ),
            WorkflowNode(
                node_id="query_api",
                node_type="api",
                name="Fetch API Failure Details",
                tool_id="api.batch_request",
                depends_on=["extract_portal"],
                inputs={
                    "items": "{{nodes.extract_portal.items}}",
                    "url_template": f"{fixture_server.base_url}/api/tests/{{item}}",
                    "method": "GET",
                    "expected_status": 200,
                    "json_schema": schema,
                },
            ),
            WorkflowNode(
                node_id="export_csv",
                node_type="data",
                name="Export CSV Report",
                tool_id="data.export_csv",
                depends_on=["query_api"],
                inputs={
                    "rows": "{{nodes.query_api.results}}",
                    "filename": "example_a_failed_tests.csv",
                },
            ),
        ],
    )
    res = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(wf), timeout=45.0
    )
    assert res.status == WorkflowStatus.COMPLETED
    assert res.node_results["extract_portal"]["items"] == ["TC-101", "TC-104"]
    assert res.node_results["query_api"]["count"] == 2
    csv_path = Path(res.node_results["export_csv"]["file_path"])
    assert csv_path.exists()
    content = csv_path.read_text(encoding="utf-8")
    assert "TC-101" in content and "TC-104" in content

    # Verify tamper-evident journal + HTML/JSON/CSV execution reports
    ok, _ = platform_app.journal.verify_integrity(res.execution_id)
    assert ok is True
    for fmt in ("html", "json", "csv"):
        rpt = platform_app.reports.generate(res.execution_id, fmt=fmt)
        assert rpt.exists() and rpt.stat().st_size > 0


def test_example_b_and_c_nl_agent_planning_and_specialist_handoff(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Example B & C: Natural-language planning + multi-agent specialist handoff execution."""
    agent = AgentDefinition(
        name="QA Planner Agent",
        role="planner",
        model_provider_id="rule_planner",
        autonomy_mode=AutonomyMode.TRUSTED_AUTONOMOUS,
    )
    profile = PermissionProfile(autonomy_mode=AutonomyMode.TRUSTED_AUTONOMOUS)

    wf, rep, res = platform_app.runtime.run_sync(
        platform_app.agent_runtime.plan_and_execute(
            agent=agent,
            objective="Find all failed test cases from the QA portal, check the API response, and prepare a CSV report.",
            profile=profile,
            initial_variables={
                "base_url": fixture_server.base_url,
                "api_base_url": fixture_server.base_url,
            },
        ),
        timeout=45.0,
    )
    assert rep.valid is True
    assert len(wf.nodes) == 3
    assert res.status == WorkflowStatus.COMPLETED

    # Multi-agent specialist handoff (Example C)
    specialists = [
        AgentDefinition(name="Planner", role="planner"),
        AgentDefinition(name="Browser Specialist", role="browser"),
        AgentDefinition(name="API Specialist", role="api_exec"),
        AgentDefinition(name="Reporter", role="reporter"),
    ]
    res2 = platform_app.runtime.run_sync(
        platform_app.agent_runtime.run_specialist_handoff(
            agents=specialists,
            workflow=wf,
            profile=profile,
            initial_variables={
                "base_url": fixture_server.base_url,
                "api_base_url": fixture_server.base_url,
            },
        ),
        timeout=45.0,
    )
    assert res2.status == WorkflowStatus.COMPLETED
    events = platform_app.journal.list_events(execution_id=res2.execution_id, event_type="agent_selected")
    assert len(events) == 4


def test_example_d_retry_checkpoint_resume_and_compensation(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Example D: Transient 503 retry, durable checkpoint pause/resume without duplicate POST, and compensation."""
    wf = WorkflowDefinition(
        name="Example D: Durable Recovery",
        nodes=[
            WorkflowNode(
                node_id="create_order",
                node_type="api",
                name="Create Order (Non-Idempotent)",
                tool_id="api.request",
                side_effect=SideEffectType.COMPENSATABLE,
                inputs={
                    "method": "POST",
                    "url": f"{fixture_server.base_url}/api/orders",
                    "json_body": {"order_id": "ORD-900"},
                    "expected_status": 201,
                },
            ),
            WorkflowNode(
                node_id="flaky_call",
                node_type="api",
                name="Flaky Downstream API",
                tool_id="api.request",
                depends_on=["create_order"],
                retry_policy=RetryPolicy(max_attempts=3, initial_delay_seconds=0.05),
                inputs={
                    "method": "GET",
                    "url": f"{fixture_server.base_url}/api/flaky",
                    "expected_status": 200,
                },
            ),
        ],
    )
    # 1. Simulate interruption right after create_order
    paused = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(wf, stop_after_node_id="create_order")
    )
    assert paused.status == WorkflowStatus.PAUSED
    assert fixture_server.created_orders == ["ORD-900"]

    # 2. Resume from persisted SQLite checkpoint
    chk = platform_app.checkpoints.get_latest(paused.execution_id)
    assert chk is not None
    assert "create_order" in chk.completed_nodes

    resumed = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(wf, resume_checkpoint=chk)
    )
    assert resumed.status == WorkflowStatus.COMPLETED
    # Order was NOT duplicated on resume!
    assert fixture_server.created_orders == ["ORD-900"]
    # Flaky endpoint retried and succeeded on attempt 2
    assert fixture_server.flaky_calls == 2

    # 3. Compensation test: downstream failure triggers DELETE compensation for created order
    comp_wf = WorkflowDefinition(
        name="Compensation Test",
        nodes=[
            WorkflowNode(
                node_id="create_ord",
                node_type="api",
                name="Create Order",
                tool_id="api.request",
                compensation_tool_id="api.request",
                compensation_inputs={
                    "method": "DELETE",
                    "url": f"{fixture_server.base_url}/api/orders/ORD-COMP",
                },
                inputs={
                    "method": "POST",
                    "url": f"{fixture_server.base_url}/api/orders",
                    "json_body": {"order_id": "ORD-COMP"},
                    "expected_status": 201,
                },
            ),
            WorkflowNode(
                node_id="fail_step",
                node_type="api",
                name="Failing Step",
                tool_id="api.request",
                depends_on=["create_ord"],
                inputs={
                    "method": "GET",
                    "url": f"{fixture_server.base_url}/api/tests/MISSING",
                    "expected_status": 200,
                },
            ),
        ],
    )
    comp_res = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(comp_wf)
    )
    assert comp_res.status == WorkflowStatus.FAILED
    assert "create_ord" in comp_res.compensated_nodes
    assert "ORD-COMP" in fixture_server.deleted_orders


def test_example_e_approval_gated_delete_reject_and_approve(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Example E: Destructive DELETE pauses for approval; rejection blocks execution, approval allows it."""
    del_wf = WorkflowDefinition(
        name="Example E: Approval-Controlled DELETE",
        nodes=[
            WorkflowNode(
                node_id="del_order",
                node_type="api",
                name="Delete Order ORD-77",
                tool_id="api.request",
                risk_level=RiskLevel.HIGH,
                side_effect=SideEffectType.IRREVERSIBLE,
                inputs={
                    "method": "DELETE",
                    "url": f"{fixture_server.base_url}/api/orders/ORD-77",
                    "expected_status": 200,
                },
            )
        ],
    )
    profile = PermissionProfile(autonomy_mode=AutonomyMode.APPROVE_WORKFLOW)

    # 1. Reject
    platform_app.approvals.auto_handler = lambda r: ApprovalDecision(
        approval_id=r.approval_id, approved=False, scope="reject", comment="Denied by reviewer"
    )
    rejected = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(del_wf, profile=profile)
    )
    assert rejected.status == WorkflowStatus.CANCELLED
    assert "ORD-77" not in fixture_server.deleted_orders

    # 2. Approve
    platform_app.approvals.auto_handler = lambda r: ApprovalDecision(
        approval_id=r.approval_id, approved=True, scope="once", comment="Approved by reviewer"
    )
    approved = platform_app.runtime.run_sync(
        platform_app.workflow_engine.execute(del_wf, profile=profile)
    )
    assert approved.status == WorkflowStatus.COMPLETED
    assert "ORD-77" in fixture_server.deleted_orders


def test_openapi_import_mcp_discovery_and_parallel_branches(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    """Verify OpenAPI 3.0 import, MCP tool discovery/invocation, and parallel DAG branch execution."""
    # OpenAPI import
    spec = platform_app.runtime.run_sync(
        platform_app.openapi_catalog.import_from_url(f"{fixture_server.base_url}/openapi.json")
    )
    assert spec.name == "AutoSpydy Fixture API"
    assert len(spec.operations) == 3

    # MCP server discovery & invocation
    platform_app.mcp_client.add_server(
        McpServerConfig(
            server_id="local_mcp",
            name="Local Release MCP",
            endpoint_url=f"{fixture_server.base_url}/mcp",
        )
    )
    ok, msg = platform_app.runtime.run_sync(
        platform_app.mcp_client.test_connectivity("local_mcp")
    )
    assert ok is True
    tools = platform_app.runtime.run_sync(
        platform_app.mcp_client.discover_and_register("local_mcp", platform_app.tools)
    )
    assert len(tools) == 1
    mcp_res = platform_app.runtime.run_sync(
        platform_app.tools.invoke(
            "mcp.local_mcp.get_release_status",
            {"env": "staging"},
            profile=PermissionProfile(autonomy_mode=AutonomyMode.TRUSTED_AUTONOMOUS),
            approval_granted=True,
        )
    )
    assert mcp_res.success is True
    assert mcp_res.output["gate"] == "GREEN"

    # Parallel independent branches in one DAG
    par_wf = WorkflowDefinition(
        name="Parallel API Fan-Out",
        nodes=[
            WorkflowNode(node_id="b1", node_type="api", name="Branch 1", tool_id="api.request", inputs={"method": "GET", "url": f"{fixture_server.base_url}/api/health", "expected_status": 200}),
            WorkflowNode(node_id="b2", node_type="api", name="Branch 2", tool_id="api.request", inputs={"method": "GET", "url": f"{fixture_server.base_url}/api/tests/TC-101", "expected_status": 200}),
            WorkflowNode(node_id="b3", node_type="api", name="Branch 3", tool_id="api.request", inputs={"method": "GET", "url": f"{fixture_server.base_url}/api/tests/TC-104", "expected_status": 200}),
            WorkflowNode(node_id="join", node_type="end", name="Join", depends_on=["b1", "b2", "b3"]),
        ],
    )
    par_res = platform_app.runtime.run_sync(platform_app.workflow_engine.execute(par_wf))
    assert par_res.status == WorkflowStatus.COMPLETED
    assert par_res.node_results["b1"]["body"]["status"] == "healthy"
    assert par_res.node_results["b2"]["body"]["id"] == "TC-101"
    assert par_res.node_results["b3"]["body"]["id"] == "TC-104"

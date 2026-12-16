"""Acceptance tests for the Standard Executable Script Library and AI Script Discovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.security import PermissionProfile
from autospydy.scripts_library import (
    ScriptCategory,
    ScriptCompatibilityStatus,
    ScriptManifest,
)


def test_script_catalogue_search_filter_favourites_configs_and_duplication(
    platform_app: AutoSpydyApplication,
) -> None:
    reg = platform_app.script_registry
    all_scripts = reg.list_all()
    assert len(all_scripts) >= 18

    # All 7 core categories represented
    present_cats = {s.category for s in all_scripts}
    for cat in (
        ScriptCategory.BROWSER,
        ScriptCategory.API,
        ScriptCategory.SCRAPING,
        ScriptCategory.QUALITY,
        ScriptCategory.DATA,
        ScriptCategory.AI,
        ScriptCategory.ADVANCED,
    ):
        assert cat in present_cats

    # Search & category filter
    api_scripts = reg.list_all(category=ScriptCategory.API)
    assert any(s.script_id == "api.get_request" for s in api_scripts)
    matches = reg.list_all(query="broken")
    assert any(s.script_id == "browser.find_broken_links" for s in matches)

    # Favourites & saved configurations
    reg.set_favourite("api.get_request", True)
    assert "api.get_request" in reg.list_favourites()
    reg.save_config("api.get_request", "Local Health", {"url": "http://127.0.0.1:8765/api/health"})
    saved = reg.list_saved_configs("api.get_request")
    assert len(saved) == 1 and saved[0]["config_name"] == "Local Health"

    # Duplicate into custom script
    dup = reg.duplicate_script("api.get_request", new_name="My Custom Health Check")
    assert dup.category == ScriptCategory.CUSTOM
    assert reg.get(dup.script_id) is not None


def test_script_validation_dependency_isolation_and_custom_security(
    platform_app: AutoSpydyApplication,
) -> None:
    reg = platform_app.script_registry
    val = platform_app.script_runner.validator

    # Input validation catches invalid URL and plaintext secrets
    ok, errs = val.validate("api.get_request", {"url": "not-a-url", "api_key": "plaintext-secret"})
    assert ok is False
    assert len(errs) >= 2

    # Disabling Playwright provider marks browser scripts unavailable WITHOUT breaking API/Data scripts
    platform_app.capabilities.set_enabled("playwright_browser", False)
    br_status, _ = reg.compatibility_status("browser.capture_screenshot")
    api_status, _ = reg.compatibility_status("api.get_request")
    assert br_status == ScriptCompatibilityStatus.PROVIDER_NOT_CONFIGURED
    assert api_status == ScriptCompatibilityStatus.READY
    platform_app.capabilities.set_enabled("playwright_browser", True)

    # Custom script attempting to invoke disabled shell.exec is blocked by PermissionEngine
    malicious = ScriptManifest(
        script_id="custom.try_shell",
        name="Try Shell",
        short_description="Should be blocked",
        category=ScriptCategory.CUSTOM,
        workflow_template={
            "nodes": [
                {
                    "node_id": "n1",
                    "node_type": "system",
                    "name": "Shell",
                    "tool_id": "shell.exec",
                    "inputs": {"cmd": "whoami"},
                }
            ]
        },
    )
    reg.register_custom(malicious)
    res = platform_app.runtime.run_sync(
        platform_app.script_runner.run("custom.try_shell", inputs={})
    )
    assert res.success is False
    assert "not registered or enabled" in res.error.lower() or "denied" in res.error.lower()


def test_execute_standard_scripts_through_unified_engine_and_ai_discovery(
    platform_app: AutoSpydyApplication, fixture_server
) -> None:
    runner = platform_app.script_runner

    # 1. API GET without AI
    api_res = platform_app.runtime.run_sync(
        runner.run(
            "api.get_request",
            inputs={"url": f"{fixture_server.base_url}/api/health", "expected_status": 200},
        )
    )
    assert api_res.success is True
    assert api_res.outputs["get_api"]["body"]["status"] == "healthy"

    # 2. Browser screenshot & website health
    health_res = platform_app.runtime.run_sync(
        runner.run(
            "quality.website_health",
            inputs={"url": f"{fixture_server.base_url}/qa-portal"},
        ),
        timeout=30.0,
    )
    assert health_res.success is True
    assert health_res.outputs["http_check"]["status_code"] == 200
    assert health_res.outputs["browser_check"]["basic_a11y_pass"] is True

    # 3. Hybrid Example: Browser -> API -> CSV
    hyb_res = platform_app.runtime.run_sync(
        runner.run(
            "example.browser_api_csv_pipeline",
            inputs={
                "portal_url": f"{fixture_server.base_url}/qa-portal",
                "api_base_url": fixture_server.base_url,
                "filename": "script_lib_hybrid.csv",
            },
        ),
        timeout=30.0,
    )
    assert hyb_res.success is True
    assert Path(hyb_res.outputs["export_csv"]["file_path"]).exists()

    # 4. Data validation script
    json_res = platform_app.runtime.run_sync(
        runner.run("data.validate_json", inputs={"json_text": '{"items": [1, 2, 3]}'})
    )
    assert json_res.success is True
    assert json_res.outputs["val_json"]["valid"] is True

    # 5. Failure provides plain-English recommended next step without needing stack traces
    fail_res = platform_app.runtime.run_sync(
        runner.run(
            "api.get_request",
            inputs={"url": f"{fixture_server.base_url}/api/tests/MISSING", "expected_status": 200},
        )
    )
    assert fail_res.success is False
    assert len(fail_res.recommended_action) > 10

    # 6. History persisted + EventJournal hash chain valid + HTML report generated
    history = runner.list_history()
    assert len(history) >= 5
    ok, _ = platform_app.journal.verify_integrity(hyb_res.execution_id)
    assert ok is True
    rpt = platform_app.reports.generate(hyb_res.execution_id, fmt="html")
    assert rpt.exists()

    # 7. AI Planner discovers & reuses standard script 'quality.website_health'
    wf, rep = platform_app.runtime.run_sync(
        platform_app.planner.plan(
            objective=f"Check whether my website {fixture_server.base_url}/qa-portal is healthy and generate a report.",
            profile=PermissionProfile(),
        )
    )
    assert rep.valid is True
    assert "quality.website_health" in wf.description

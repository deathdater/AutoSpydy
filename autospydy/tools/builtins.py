"""Built-in tool registration wiring browser, API, data, and filesystem tools safely."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from autospydy.browser.adapters.playwright_adapter import PlaywrightBrowserProvider
from autospydy.core.contracts import RiskLevel, SideEffectType, ToolDefinition
from autospydy.core.security import PermissionEngine
from autospydy.integrations.api.client import HttpxApiClient
from autospydy.tools.registry.tool_registry import ToolRegistry


def register_builtin_tools(
    registry: ToolRegistry,
    api_client: HttpxApiClient,
    browser_provider: PlaywrightBrowserProvider,
    exports_dir: Path,
) -> None:
    """Register all standard AutoSpydy tools with explicit risk & side-effect metadata."""

    # 1. API Request Tool
    async def _api_request(inputs: dict[str, Any]) -> dict[str, Any]:
        return await api_client.request(
            method=str(inputs.get("method", "GET")),
            url=str(inputs["url"]),
            headers=inputs.get("headers"),
            params=inputs.get("params"),
            json_body=inputs.get("json_body"),
            data=inputs.get("data"),
            auth=inputs.get("auth"),
            timeout_seconds=float(inputs.get("timeout_seconds", 15.0)),
            expected_status=inputs.get("expected_status"),
            json_schema=inputs.get("json_schema"),
            assertions=inputs.get("assertions"),
        )

    registry.register(
        ToolDefinition(
            tool_id="api.request",
            name="HTTP / REST API Request",
            description="Execute an HTTP/REST/GraphQL request with optional auth ref, assertions, and JSON Schema validation.",
            provider="httpx_api",
            category="api",
            input_schema={"type": "object", "required": ["url"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.IDEMPOTENT,
        ),
        _api_request,
    )

    # 2. API Batch Chain Tool (call API for each item in a list)
    async def _api_batch(inputs: dict[str, Any]) -> dict[str, Any]:
        items = list(inputs.get("items") or [])
        url_template = str(inputs["url_template"])
        method = str(inputs.get("method", "GET"))
        expected_status = inputs.get("expected_status")
        json_schema = inputs.get("json_schema")
        results: list[dict[str, Any]] = []
        for item in items:
            url = url_template.replace("{item}", str(item))
            res = await api_client.request(
                method=method,
                url=url,
                expected_status=expected_status,
                json_schema=json_schema,
            )
            results.append({"item": item, "status_code": res["status_code"], "body": res["body"]})
        return {"count": len(results), "results": results}

    registry.register(
        ToolDefinition(
            tool_id="api.batch_request",
            name="API Batch / Chained Request",
            description="Execute a templated HTTP request for each extracted item and aggregate results.",
            provider="httpx_api",
            category="api",
            input_schema={"type": "object", "required": ["items", "url_template"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _api_batch,
    )

    # 3. Browser Extract Tool (opens isolated session, navigates, extracts matching items/text)
    async def _browser_extract(inputs: dict[str, Any]) -> dict[str, Any]:
        url = str(inputs["url"])
        selector = str(inputs.get("selector", "body"))
        headless = bool(inputs.get("headless", True))
        session = await browser_provider.create_session(headless=headless)
        try:
            nav = await browser_provider.navigate(session, url)
            extracted = await browser_provider.execute_action(
                session, "extract_all", {"selector": selector}
            )
            shot = None
            if inputs.get("capture_screenshot", False):
                shot = (await browser_provider.execute_action(session, "screenshot", {})).get(
                    "screenshot_path"
                )
            return {
                "url": nav["url"],
                "title": nav["title"],
                "items": extracted["items"],
                "count": extracted["count"],
                "screenshot_path": shot,
            }
        finally:
            await browser_provider.close_session(session)

    registry.register(
        ToolDefinition(
            tool_id="browser.extract",
            name="Browser Page Extract",
            description="Open a web page in an isolated Playwright session and extract structured items via CSS selector.",
            provider="playwright_browser",
            category="browser",
            input_schema={"type": "object", "required": ["url", "selector"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _browser_extract,
    )

    # 4. Data Export CSV Tool
    def _export_csv(inputs: dict[str, Any]) -> dict[str, Any]:
        rows = list(inputs.get("rows") or [])
        filename = str(inputs.get("filename", "autospydy_report.csv"))
        target = PermissionEngine.validate_safe_path(exports_dir, exports_dir / filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        flat_rows: list[dict[str, Any]] = []
        for r in rows:
            if isinstance(r, dict):
                flat = {}
                for k, v in r.items():
                    if isinstance(v, dict):
                        for sk, sv in v.items():
                            flat[f"{k}_{sk}"] = sv
                    else:
                        flat[k] = v
                flat_rows.append(flat)
            else:
                flat_rows.append({"value": r})
        fieldnames = list(flat_rows[0].keys()) if flat_rows else ["value"]
        with target.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(flat_rows)
        return {"file_path": str(target), "row_count": len(flat_rows)}

    registry.register(
        ToolDefinition(
            tool_id="data.export_csv",
            name="Export Dataset to CSV",
            description="Write structured records to a validated CSV file inside the workspace exports directory.",
            provider="builtin",
            category="data",
            input_schema={"type": "object", "required": ["rows"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.IDEMPOTENT,
        ),
        _export_csv,
    )

    # 5. Data Summarize / Filter Tool
    def _data_filter(inputs: dict[str, Any]) -> dict[str, Any]:
        rows = list(inputs.get("rows") or [])
        field = str(inputs.get("field", ""))
        equals = inputs.get("equals")
        filtered = [r for r in rows if isinstance(r, dict) and r.get(field) == equals] if field else rows
        return {"count": len(filtered), "rows": filtered}

    registry.register(
        ToolDefinition(
            tool_id="data.filter",
            name="Filter Records",
            description="Filter structured records by field value.",
            provider="builtin",
            category="data",
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _data_filter,
    )

    # 6. Disabled-by-default Shell Tool (for safety verification)
    def _shell_blocked(_inputs: dict[str, Any]) -> dict[str, Any]:
        raise PermissionError("Shell execution is disabled by default.")

    registry.register(
        ToolDefinition(
            tool_id="shell.exec",
            name="Shell Command (Disabled by Default)",
            description="Disabled by default; requires explicit policy enablement and human approval.",
            provider="builtin",
            category="system",
            risk_level=RiskLevel.CRITICAL,
            side_effect=SideEffectType.IRREVERSIBLE,
            enabled=False,
        ),
        _shell_blocked,
    )

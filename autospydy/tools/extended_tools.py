"""Extended deterministic tools backing the Standard Executable Script Library."""

from __future__ import annotations

import csv
import json
import socket
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from autospydy.browser.adapters.playwright_adapter import PlaywrightBrowserProvider
from autospydy.core.contracts import RiskLevel, SideEffectType, ToolDefinition
from autospydy.core.security import PermissionEngine
from autospydy.integrations.api.client import HttpxApiClient
from autospydy.tools.registry.tool_registry import ToolRegistry


def _parse_html(html: str) -> Any:
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "lxml")


def register_extended_tools(
    registry: ToolRegistry,
    api_client: HttpxApiClient,
    browser_provider: PlaywrightBrowserProvider,
    exports_dir: Path,
    workspace_dir: Path,
) -> None:
    """Register browser, quality, scraping, and file/data tools for standard scripts."""

    # --- Browser: Screenshot & Availability / Title / Timing / Console / Links / Metadata / Table / Form ---
    async def _browser_inspect(inputs: dict[str, Any]) -> dict[str, Any]:
        url = str(inputs["url"])
        headless = bool(inputs.get("headless", True))
        mode = str(inputs.get("mode", "availability"))
        expected_title = str(inputs.get("expected_title", ""))
        selector = str(inputs.get("selector", ""))
        viewport_w = int(inputs.get("viewport_width", 1280))
        viewport_h = int(inputs.get("viewport_height", 800))

        t0 = time.monotonic()
        session = await browser_provider.create_session(headless=headless)
        console_errors: list[str] = []
        failed_requests: list[str] = []
        try:
            page = session["page"]
            await page.set_viewport_size({"width": viewport_w, "height": viewport_h})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("requestfailed", lambda r: failed_requests.append(r.url))

            nav = await browser_provider.navigate(session, url)
            load_ms = int((time.monotonic() - t0) * 1000)
            result: dict[str, Any] = {
                "url": nav["url"],
                "title": nav["title"],
                "status": nav["status"],
                "load_time_ms": load_ms,
                "console_errors": console_errors,
                "failed_requests": failed_requests,
            }

            if expected_title and expected_title not in nav["title"]:
                raise AssertionError(
                    f"Page title mismatch: expected '{expected_title}' in '{nav['title']}'"
                )

            if mode == "screenshot" or inputs.get("capture_screenshot"):
                shot = await browser_provider.execute_action(session, "screenshot", {})
                result["screenshot_path"] = shot.get("screenshot_path", "")

            if mode in ("links", "broken_links"):
                html = await page.content()
                soup = _parse_html(html)
                links = [
                    {"text": a.get_text(" ", strip=True), "href": urljoin(nav["url"], a["href"])}
                    for a in soup.find_all("a", href=True)
                ]
                result["links"] = links
                result["link_count"] = len(links)
                if mode == "broken_links":
                    broken: list[dict[str, Any]] = []
                    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                        for lnk in links[:30]:
                            href = lnk["href"]
                            if not href.startswith(("http://", "https://")):
                                continue
                            try:
                                r = await client.get(href)
                                if r.status_code >= 400:
                                    broken.append({"url": href, "status": r.status_code})
                            except Exception as exc:
                                broken.append({"url": href, "error": str(exc)})
                    result["broken_links"] = broken
                    result["broken_count"] = len(broken)

            if mode in ("metadata", "seo", "accessibility"):
                html = await page.content()
                soup = _parse_html(html)
                metas = {
                    (m.get("name") or m.get("property")): m.get("content", "")
                    for m in soup.find_all("meta")
                    if (m.get("name") or m.get("property"))
                }
                imgs = soup.find_all("img")
                missing_alt = [img.get("src", "") for img in imgs if not img.get("alt")]
                h1s = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
                result["metadata"] = metas
                result["h1_headings"] = h1s
                result["images_count"] = len(imgs)
                result["images_missing_alt"] = missing_alt
                result["basic_a11y_pass"] = len(missing_alt) == 0 and bool(nav["title"])

            if mode == "table":
                html = await page.content()
                soup = _parse_html(html)
                tbl = soup.select_one(selector) if selector else soup.find("table")
                rows: list[dict[str, str]] = []
                if tbl:
                    headers = [th.get_text(" ", strip=True) for th in tbl.find_all("th")]
                    for tr in tbl.find_all("tr"):
                        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                        if cells:
                            rows.append(
                                {
                                    headers[i] if i < len(headers) else f"col_{i + 1}": v
                                    for i, v in enumerate(cells)
                                }
                            )
                result["rows"] = rows
                result["row_count"] = len(rows)

            if mode == "verify_element" and selector:
                count = await page.locator(selector).count()
                if count < 1:
                    raise AssertionError(f"Element '{selector}' not found on {url}")
                result["element_count"] = count

            if mode == "fill_form":
                fields = inputs.get("fields") or {}
                for sel, val in fields.items():
                    await page.locator(str(sel)).first.fill(str(val))
                submit_sel = str(inputs.get("submit_selector", ""))
                if submit_sel:
                    await page.locator(submit_sel).first.click()
                    await page.wait_for_timeout(300)
                result["final_url"] = page.url
                result["final_title"] = await page.title()

            return result
        finally:
            await browser_provider.close_session(session)

    registry.register(
        ToolDefinition(
            tool_id="browser.inspect",
            name="Browser Inspection & Quality Check",
            description="Run Playwright availability, screenshot, title, links, broken-link, table, metadata, SEO, basic a11y, or form checks.",
            provider="playwright_browser",
            category="browser",
            input_schema={"type": "object", "required": ["url"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _browser_inspect,
    )

    # --- Quality: HTTP / Redirect / SSL / Sitemap Checks ---
    async def _quality_http_check(inputs: dict[str, Any]) -> dict[str, Any]:
        url = str(inputs["url"])
        mode = str(inputs.get("mode", "availability"))
        t0 = time.monotonic()

        if mode == "ssl":
            parsed = urlparse(url)
            host = parsed.hostname or ""
            port = parsed.port or 443
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=5.0) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                    cert = ssock.getpeercert()
            not_after = cert.get("notAfter", "") if cert else ""
            return {"host": host, "port": port, "not_after": not_after, "valid": bool(cert)}

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        redirects = [str(h.url) for h in resp.history]

        out: dict[str, Any] = {
            "url": str(resp.url),
            "status_code": resp.status_code,
            "ok": 200 <= resp.status_code < 400,
            "elapsed_ms": elapsed_ms,
            "redirect_chain": redirects,
            "headers": dict(resp.headers),
        }
        if mode == "sitemap":
            out["contains_urlset"] = "<urlset" in resp.text or "<sitemapindex" in resp.text
        return out

    registry.register(
        ToolDefinition(
            tool_id="quality.http_check",
            name="Website HTTP / Redirect / SSL / Sitemap Check",
            description="Check HTTP availability, redirect chains, response timing, SSL certificate expiry, or sitemap XML.",
            provider="httpx_api",
            category="quality",
            input_schema={"type": "object", "required": ["url"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _quality_http_check,
    )

    # --- File & Data Automation Tools ---
    def _resolve_file(path_str: str) -> Path:
        p = Path(path_str)
        if not p.is_absolute():
            p = workspace_dir / p
        return PermissionEngine.validate_safe_path(workspace_dir, p)

    def _data_file_ops(inputs: dict[str, Any]) -> dict[str, Any]:
        op = str(inputs.get("operation", "validate_json"))
        if op == "validate_json":
            raw = inputs.get("json_text")
            if raw is None and inputs.get("path"):
                raw = _resolve_file(str(inputs["path"])).read_text(encoding="utf-8")
            parsed = json.loads(str(raw or "{}"))
            return {"valid": True, "type": type(parsed).__name__, "size": len(parsed) if hasattr(parsed, "__len__") else 1}

        if op == "validate_csv":
            path = _resolve_file(str(inputs["path"]))
            required_cols = list(inputs.get("required_columns") or [])
            with path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                cols = list(reader.fieldnames or [])
                rows = list(reader)
            missing = [c for c in required_cols if c not in cols]
            return {
                "valid": len(missing) == 0,
                "columns": cols,
                "missing_columns": missing,
                "row_count": len(rows),
            }

        if op == "csv_to_json":
            src = _resolve_file(str(inputs["path"]))
            out_name = str(inputs.get("output_filename", src.stem + ".json"))
            dst = PermissionEngine.validate_safe_path(exports_dir, exports_dir / out_name)
            with src.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            dst.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
            return {"file_path": str(dst), "row_count": len(rows)}

        if op == "json_to_csv":
            src = _resolve_file(str(inputs["path"]))
            rows = json.loads(src.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                rows = [rows]
            out_name = str(inputs.get("output_filename", src.stem + ".csv"))
            dst = PermissionEngine.validate_safe_path(exports_dir, exports_dir / out_name)
            cols = list(rows[0].keys()) if rows and isinstance(rows[0], dict) else ["value"]
            with dst.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=cols)
                writer.writeheader()
                for r in rows:
                    writer.writerow(r if isinstance(r, dict) else {"value": r})
            return {"file_path": str(dst), "row_count": len(rows)}

        if op == "compare_csv":
            p1 = _resolve_file(str(inputs["path_a"]))
            p2 = _resolve_file(str(inputs["path_b"]))
            with p1.open("r", encoding="utf-8", newline="") as f1, p2.open("r", encoding="utf-8", newline="") as f2:
                r1 = list(csv.DictReader(f1))
                r2 = list(csv.DictReader(f2))
            s1 = {json.dumps(r, sort_keys=True) for r in r1}
            s2 = {json.dumps(r, sort_keys=True) for r in r2}
            return {
                "identical": s1 == s2,
                "only_in_a": len(s1 - s2),
                "only_in_b": len(s2 - s1),
                "common": len(s1 & s2),
            }

        if op == "dedupe":
            rows = list(inputs.get("rows") or [])
            seen: set[str] = set()
            unique = []
            for r in rows:
                sig = json.dumps(r, sort_keys=True, ensure_ascii=False)
                if sig not in seen:
                    seen.add(sig)
                    unique.append(r)
            return {"original_count": len(rows), "unique_count": len(unique), "duplicates_removed": len(rows) - len(unique), "rows": unique}

        if op == "summary_stats":
            rows = list(inputs.get("rows") or [])
            keys = sorted({k for r in rows if isinstance(r, dict) for k in r.keys()})
            return {"row_count": len(rows), "columns": keys, "column_count": len(keys)}

        raise ValueError(f"Unsupported data operation: {op}")

    registry.register(
        ToolDefinition(
            tool_id="data.file_ops",
            name="File & Data Automation Operations",
            description="Validate CSV/JSON, transform CSV <-> JSON, compare CSV files, deduplicate records, and compute summary statistics.",
            provider="builtin",
            category="data",
            input_schema={"type": "object", "required": ["operation"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.IDEMPOTENT,
        ),
        _data_file_ops,
    )

    # --- AI-Assisted Explain Failure Tool ---
    def _explain_failure(inputs: dict[str, Any]) -> dict[str, Any]:
        err = str(inputs.get("error_message", ""))
        lower = err.lower()
        if "timeout" in lower:
            advice = "The target took too long to respond. Verify network reachability, increase timeout, or check if the service is overloaded."
        elif "401" in lower or "403" in lower or "unauthorized" in lower:
            advice = "Authentication or authorization failed. Verify your credential reference in Settings and ensure the token has not expired."
        elif "404" in lower or "not found" in lower:
            advice = "The requested URL, endpoint, or element was not found. Double-check the URL path or CSS selector."
        elif "approval" in lower or "rejected" in lower:
            advice = "Execution paused or stopped because human approval was denied or timed out. Review pending approvals in Activity & Reports."
        elif "offline mode" in lower:
            advice = "Strict Offline Mode blocked an external network call. Disable Offline Mode in Settings or target a local resource."
        elif "status assertion" in lower:
            advice = "The API returned an unexpected HTTP status code. Inspect the response payload in Technical View."
        else:
            advice = "Review the step inputs, target availability, and Technical View logs to pinpoint the root cause."
        return {"error": err, "plain_english_explanation": advice}

    registry.register(
        ToolDefinition(
            tool_id="ai.explain_failure",
            name="Explain Failed Execution",
            description="Translate a technical failure into a clear plain-English explanation and recommended next step.",
            provider="rule_planner",
            category="ai",
            input_schema={"type": "object", "required": ["error_message"]},
            risk_level=RiskLevel.LOW,
            side_effect=SideEffectType.READ_ONLY,
        ),
        _explain_failure,
    )

"""Playwright BrowserProvider adapter (lazy-imported so missing Playwright never blocks startup)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from autospydy.core.contracts import BrowserProvider, new_id


class PlaywrightBrowserProvider(BrowserProvider):
    """Implements BrowserProvider using Playwright async API with isolated BrowserContexts."""

    provider_id = "playwright_browser"
    display_name = "Playwright Browser Automation"

    def __init__(self, screenshots_dir: Path | None = None) -> None:
        self.screenshots_dir = screenshots_dir
        self._pw: Any = None
        self._browsers: dict[tuple[str, bool], Any] = {}
        self._sessions: dict[str, dict[str, Any]] = {}
        self._lock: asyncio.Lock | None = None

    def _get_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def _ensure_browser(self, browser_type: str = "chromium", headless: bool = True) -> Any:
        key = (browser_type, headless)
        if key in self._browsers and self._browsers[key].is_connected():
            return self._browsers[key]
        if self._pw is None:
            from playwright.async_api import async_playwright

            self._pw = await async_playwright().start()
        launcher = getattr(self._pw, browser_type)
        browser = await launcher.launch(headless=headless)
        self._browsers[key] = browser
        return browser

    async def create_session(
        self, headless: bool = True, timeout_ms: int = 15000, browser_type: str = "chromium"
    ) -> dict[str, Any]:
        async with self._get_lock():
            browser = await self._ensure_browser(browser_type=browser_type, headless=headless)
            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.set_default_timeout(timeout_ms)
            page = await ctx.new_page()
            sid = new_id("bses")
            session = {"session_id": sid, "context": ctx, "page": page}
            self._sessions[sid] = session
            return session

    async def navigate(self, session: Any, url: str, timeout_ms: int = 30000) -> dict[str, Any]:
        page = session["page"]
        resp = await page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        return {
            "url": page.url,
            "title": await page.title(),
            "status": resp.status if resp else None,
        }

    async def execute_action(
        self, session: Any, action: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        page = session["page"]
        act = action.lower()
        selector = str(params.get("selector", ""))
        value = str(params.get("value", ""))

        if act == "navigate":
            return await self.navigate(session, value or str(params.get("url", "")))
        if act == "click":
            await page.locator(selector).first.click()
            return {"action": "click", "selector": selector, "url": page.url}
        if act == "fill":
            await page.locator(selector).first.fill(value)
            return {"action": "fill", "selector": selector, "url": page.url}
        if act == "extract_all":
            items = await page.locator(selector).all_inner_texts()
            return {"items": [t.strip() for t in items if t.strip()], "count": len(items), "url": page.url}
        if act == "extract_text":
            text = (await page.locator(selector).first.inner_text()).strip()
            return {"text": text, "url": page.url}
        if act == "content":
            return {"html": await page.content(), "title": await page.title(), "url": page.url}
        if act == "screenshot" and self.screenshots_dir:
            self.screenshots_dir.mkdir(parents=True, exist_ok=True)
            out = self.screenshots_dir / f"{new_id('shot')}.png"
            await page.screenshot(path=str(out))
            return {"screenshot_path": str(out), "url": page.url}
        raise ValueError(f"Unsupported browser action: {action}")

    async def close_session(self, session: Any) -> None:
        sid = session.get("session_id")
        self._sessions.pop(sid, None)
        try:
            await session["context"].close()
        except Exception:
            pass

    async def close_all(self) -> None:
        for s in list(self._sessions.values()):
            await self.close_session(s)
        for b in list(self._browsers.values()):
            try:
                await b.close()
            except Exception:
                pass
        self._browsers.clear()
        if self._pw is not None:
            try:
                await self._pw.stop()
            except Exception:
                pass
            self._pw = None

"""Headless/headed Browser Automation tools via Playwright (F-501).

Uses a dedicated single-thread executor because Playwright's sync API is
thread-affine (greenlets must run on the thread that created them).
Uses system Chrome (`channel="chrome"`) when available, falling back to
bundled Chromium. Only http:// and https:// URLs are permitted.
"""

from __future__ import annotations

import atexit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import Image
from mcp.types import ToolAnnotations

import security

BASE_DIR = Path(__file__).resolve().parent.parent
SHOTS_DIR = BASE_DIR / "shots"

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright-worker")
_pw_state: dict[str, Any] = {"pw": None, "browser": None, "page": None, "headless": True}


def _ensure_page(headless: bool = True):
    from playwright.sync_api import sync_playwright

    if _pw_state["page"] is not None:
        if _pw_state["headless"] == headless and not _pw_state["page"].is_closed():
            return _pw_state["page"]
        _close_sync()

    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(channel="chrome", headless=headless)
    except Exception:
        browser = pw.chromium.launch(headless=headless)
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    _pw_state.update({"pw": pw, "browser": browser, "page": page, "headless": headless})
    return page


def _close_sync() -> str:
    try:
        if _pw_state["browser"] is not None:
            _pw_state["browser"].close()
    except Exception:
        pass
    try:
        if _pw_state["pw"] is not None:
            _pw_state["pw"].stop()
    except Exception:
        pass
    _pw_state.update({"pw": None, "browser": None, "page": None})
    return "OK: browser closed"


atexit.register(lambda: _executor.submit(_close_sync).result(timeout=5) if _pw_state["browser"] else None)


def _run_pw(fn, *args, **kwargs):
    return _executor.submit(fn, *args, **kwargs).result(timeout=90)


def register(mcp) -> None:
    @mcp.tool(annotations=RW, structured_output=False)
    def browser_open(
        url: str,
        headless: bool = True,
        wait_until: Literal["domcontentloaded", "load", "networkidle"] = "domcontentloaded",
        timeout: int = 30,
    ) -> str:
        """Open a web URL (http:// or https://, including localhost) in Playwright browser."""
        clean_url = url.strip()
        if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
            return "ERROR: only http:// and https:// URLs are allowed."

        def _do():
            page = _ensure_page(headless=headless)
            resp = page.goto(clean_url, wait_until=wait_until, timeout=max(5, min(int(timeout), 60)) * 1000)
            status = resp.status if resp else "n/a"
            return f"OK: status={status} title={page.title()!r} url={page.url}"

        security.audit_log("browser_open", f"url={clean_url!r} headless={headless}")
        try:
            return _run_pw(_do)
        except Exception as exc:
            return f"ERROR: {exc}"

    @mcp.tool(annotations=RW, structured_output=False)
    def browser_click(selector: str, timeout: int = 10) -> str:
        """Click an element in the active Playwright page using CSS selector or 'text=...'."""
        def _do():
            page = _pw_state["page"]
            if page is None or page.is_closed():
                return "ERROR: no open browser page. Call browser_open first."
            page.locator(selector).first.click(timeout=max(2, min(int(timeout), 30)) * 1000)
            return f"OK: clicked {selector!r} (url={page.url})"

        security.audit_log("browser_click", f"selector={selector!r}")
        try:
            return _run_pw(_do)
        except Exception as exc:
            return f"ERROR: {exc}"

    @mcp.tool(annotations=RW, structured_output=False)
    def browser_type(
        selector: str,
        text: str,
        press_enter: bool = False,
        clear: bool = True,
        timeout: int = 10,
    ) -> str:
        """Fill/type text into an input element on the active Playwright page."""
        def _do():
            page = _pw_state["page"]
            if page is None or page.is_closed():
                return "ERROR: no open browser page. Call browser_open first."
            loc = page.locator(selector).first
            ms = max(2, min(int(timeout), 30)) * 1000
            if clear:
                loc.fill(text, timeout=ms)
            else:
                loc.type(text, timeout=ms)
            if press_enter:
                loc.press("Enter", timeout=ms)
            return f"OK: typed {len(text)} chars into {selector!r}"

        security.audit_log("browser_type", f"selector={selector!r} len={len(text)}")
        try:
            return _run_pw(_do)
        except Exception as exc:
            return f"ERROR: {exc}"

    @mcp.tool(annotations=RO, structured_output=False)
    def browser_read(selector: str = "body", max_chars: int = 20000) -> str:
        """Read visible text content (plus title and URL) from the active Playwright page."""
        def _do():
            page = _pw_state["page"]
            if page is None or page.is_closed():
                return "ERROR: no open browser page. Call browser_open first."
            txt = page.locator(selector).first.inner_text(timeout=10000)
            limit = max(500, min(int(max_chars), 50000))
            body = txt[:limit] + ("\n... [truncated]" if len(txt) > limit else "")
            return f"title: {page.title()}\nurl: {page.url}\n--- content ---\n{body}"

        try:
            return _run_pw(_do)
        except Exception as exc:
            return f"ERROR: {exc}"

    @mcp.tool(annotations=RO, structured_output=False)
    def browser_screenshot(full_page: bool = False) -> Image:
        """Capture a screenshot of the active Playwright browser page and return it as an Image."""
        def _do():
            page = _pw_state["page"]
            if page is None or page.is_closed():
                raise RuntimeError("No open browser page. Call browser_open first.")
            SHOTS_DIR.mkdir(parents=True, exist_ok=True)
            out = SHOTS_DIR / f"browser_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:18]}.png"
            page.screenshot(path=str(out), full_page=bool(full_page))
            return str(out)

        path = _run_pw(_do)
        return Image(path=path, format="png")

    @mcp.tool(annotations=RW, structured_output=False)
    def browser_close() -> str:
        """Close the active Playwright browser session to free memory."""
        security.audit_log("browser_close", "close")
        return _run_pw(_close_sync)

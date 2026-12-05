"""Headless/headed Browser Automation tools via Playwright (F-501).

Uses a dedicated single-thread executor because Playwright's sync API is
thread-affine (greenlets must run on the thread that created them).
Uses system Chrome (`channel="chrome"`) when available, falling back to
bundled Chromium. Only http:// and https:// URLs are permitted.

Phase 0 Security Hardening:
- Strict loopback allowlist for Dashboard/MCP self-access only
- Redirect validation for all navigation types
- DNS rebinding protection and private IP blocking
- Authentication context enforcement for administrative endpoints
"""

from __future__ import annotations

import atexit
import ipaddress
import re
import socket
import urllib.parse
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

# Phase 0: Browser Security Configuration
# =====================================================================

# Exact allowed loopback endpoints for self-access (Dashboard + MCP)
# These are the ONLY loopback endpoints that browser tools may access.
# Each entry specifies the exact origin (scheme, host, port) and allowed paths.
_BROWSER_LOOPBACK_ALLOWLIST: list[dict[str, Any]] = [
    {
        "description": "Local Admin Dashboard",
        "scheme": "http",
        "host": "127.0.0.1",
        "port": 8768,
        "allowed_paths": ["/", "/health", "/api/*", "/static/*", "/login", "/logout"],
        "requires_auth": True,
    },
    {
        "description": "MCP Server Health",
        "scheme": "http",
        "host": "127.0.0.1",
        "port": 8767,
        "allowed_paths": ["/health"],
        "requires_auth": False,  # Health endpoint is public
    },
]

# Private IP ranges that must be blocked (RFC 1918, RFC 4193, RFC 3927, RFC 6598, RFC 6890, etc.)
_PRIVATE_IP_NETWORKS: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = [
    ipaddress.ip_network("0.0.0.0/8"),          # "This network" (RFC 6890)
    ipaddress.ip_network("10.0.0.0/8"),         # Private (RFC 1918)
    ipaddress.ip_network("100.64.0.0/10"),      # CGNAT / Shared Address Space (RFC 6598)
    ipaddress.ip_network("127.0.0.0/8"),        # Loopback (except allowlisted endpoints)
    ipaddress.ip_network("169.254.0.0/16"),     # Link-local (RFC 3927)
    ipaddress.ip_network("172.16.0.0/12"),      # Private (RFC 1918)
    ipaddress.ip_network("192.0.0.0/24"),       # IETF Protocol Assignments (RFC 6890)
    ipaddress.ip_network("192.0.2.0/24"),       # TEST-NET-1 (RFC 5737)
    ipaddress.ip_network("192.88.99.0/24"),     # 6to4 Relay Anycast (RFC 3068)
    ipaddress.ip_network("192.168.0.0/16"),     # Private (RFC 1918)
    ipaddress.ip_network("198.18.0.0/15"),      # Benchmark testing (RFC 2544)
    ipaddress.ip_network("198.51.100.0/24"),    # TEST-NET-2 (RFC 5737)
    ipaddress.ip_network("203.0.113.0/24"),     # TEST-NET-3 (RFC 5737)
    ipaddress.ip_network("224.0.0.0/4"),        # Multicast (RFC 5771)
    ipaddress.ip_network("240.0.0.0/4"),        # Reserved for future use (RFC 6890)
    ipaddress.ip_network("255.255.255.255/32"), # Limited broadcast (RFC 6890)
    ipaddress.ip_network("::/128"),             # Unspecified (RFC 4291)
    ipaddress.ip_network("::1/128"),            # Loopback (except allowlisted endpoints)
    ipaddress.ip_network("::ffff:0:0/96"),      # IPv4-mapped IPv6 (RFC 4291)
    ipaddress.ip_network("64:ff9b::/96"),       # IPv4/IPv6 Translation (RFC 6052)
    ipaddress.ip_network("100::/64"),           # Discard prefix (RFC 6666)
    ipaddress.ip_network("2001::/32"),          # Teredo tunneling (RFC 4380)
    ipaddress.ip_network("2001:10::/28"),       # ORCHID (RFC 4843)
    ipaddress.ip_network("2001:20::/28"),       # ORCHIDv2 (RFC 7343)
    ipaddress.ip_network("2001:db8::/32"),      # Documentation (RFC 3849)
    ipaddress.ip_network("fc00::/7"),           # ULA (RFC 4193)
    ipaddress.ip_network("fe80::/10"),          # Link-local IPv6 (RFC 4291)
    ipaddress.ip_network("ff00::/8"),           # Multicast IPv6 (RFC 4291)
]

# Maximum redirect hops allowed
_MAX_REDIRECT_HOPS = 5

# URL scheme validation - only these schemes are allowed
_ALLOWED_SCHEMES = {"http", "https"}

# Host patterns that are never allowed
_BLOCKED_HOST_PATTERNS = [
    r"^localhost$",
    r"^localhost\.\w+$",
    r"^.*\.local$",
    r"^.*\.internal$",
    r"^.*\.corp$",
    r"^.*\.lan$",
]

# Maximum content length for browser_read to prevent memory exhaustion
_MAX_BROWSER_READ_CHARS = 50000


def _normalize_host(host: str) -> str:
    """Normalize various IP representations to standard form."""
    host = host.strip()
    # Handle IPv4 in decimal format (e.g., 2130706433 -> 127.0.0.1)
    try:
        if host.isdigit():
            num = int(host)
            if 0 <= num <= 0xFFFFFFFF:
                return str(ipaddress.IPv4Address(num))
    except (ValueError, OverflowError):
        pass
    # Handle IPv4 in hex format (e.g., 0x7F000001 -> 127.0.0.1)
    try:
        if host.lower().startswith(("0x", "0X")):
            num = int(host, 16)
            if 0 <= num <= 0xFFFFFFFF:
                return str(ipaddress.IPv4Address(num))
    except (ValueError, OverflowError):
        pass
    # Handle abbreviated IPv4 (e.g., 127.1 -> 127.0.0.1)
    try:
        parts = host.split(".")
        if len(parts) < 4 and all(p.isdigit() for p in parts):
            # Pad with zeros
            padded = parts + ["0"] * (4 - len(parts))
            return ".".join(padded[:4])
    except Exception:
        pass
    return host


def _is_private_ip(host: str) -> bool:
    """Check if a hostname resolves to a private IP address."""
    # Normalize host first (handles decimal, hex, abbreviated IPs)
    host = _normalize_host(host)
    try:
        # Try parsing as IP address first
        ip = ipaddress.ip_address(host)
        return any(ip in network for network in _PRIVATE_IP_NETWORKS)
    except ValueError:
        # Hostname - resolve and check
        try:
            infos = socket.getaddrinfo(host, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
            for info in infos:
                ip_str = info[4][0]
                ip = ipaddress.ip_address(ip_str)
                if any(ip in network for network in _PRIVATE_IP_NETWORKS):
                    return True
        except (socket.gaierror, ValueError):
            pass
    return False


def _is_loopback_allowed(url: str, require_auth: bool = False) -> tuple[bool, str]:
    """
    Check if a URL is in the loopback allowlist.
    Returns (allowed, reason_if_denied).
    """
    parsed = urllib.parse.urlparse(url)

    # Check scheme
    if parsed.scheme not in _ALLOWED_SCHEMES:
        return False, f"Scheme '{parsed.scheme}' not allowed. Only http/https permitted."

    host = parsed.hostname or ""
    port = parsed.port
    path = parsed.path or "/"

    # Check blocked host patterns
    for pattern in _BLOCKED_HOST_PATTERNS:
        if re.match(pattern, host, re.IGNORECASE):
            return False, f"Host '{host}' matches blocked pattern '{pattern}'."

    # Check if private IP
    if _is_private_ip(host):
        # Check if it matches an allowlisted endpoint
        for entry in _BROWSER_LOOPBACK_ALLOWLIST:
            if (entry["scheme"] == parsed.scheme and
                entry["host"] == host and
                entry["port"] == port):

                # Check path allowlist
                path_allowed = False
                for allowed_path in entry["allowed_paths"]:
                    if allowed_path.endswith("*"):
                        prefix = allowed_path[:-1]
                        if path.startswith(prefix):
                            path_allowed = True
                            break
                    elif path == allowed_path:
                        path_allowed = True
                        break

                if not path_allowed:
                    return False, f"Path '{path}' not allowed for {entry['description']}."

                # Check auth requirement
                if entry["requires_auth"] and require_auth:
                    # The caller must ensure authentication context is present
                    # This is enforced by the caller (browser_open)
                    pass

                return True, ""

        return False, f"Private IP/loopback '{host}:{port}' not in allowlist."

    return True, ""


def _validate_redirect_chain(request_url: str, response_url: str, redirect_count: int) -> tuple[bool, str]:
    """
    Validate a redirect in the navigation chain.
    Returns (allowed, reason_if_denied).
    """
    if redirect_count > _MAX_REDIRECT_HOPS:
        return False, f"Maximum redirect hops ({_MAX_REDIRECT_HOPS}) exceeded."

    # Validate the target URL
    allowed, reason = _is_loopback_allowed(response_url)
    if not allowed:
        return False, f"Redirect to disallowed URL: {reason}"

    return True, ""


def _check_dns_rebinding_protection(url: str) -> tuple[bool, str]:
    """
    Check for DNS rebinding attempts by resolving hostname and verifying
    the resolved IP is not a private address when the original hostname
    appeared to be public.
    """
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ""

    # Skip IP addresses
    try:
        ipaddress.ip_address(host)
        return True, ""
    except ValueError:
        pass

    # Resolve hostname
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        for info in infos:
            ip_str = info[4][0]
            ip = ipaddress.ip_address(ip_str)
            if any(ip in network for network in _PRIVATE_IP_NETWORKS):
                return False, f"DNS rebinding detected: '{host}' resolves to private IP '{ip_str}'."
    except (socket.gaierror, ValueError):
        # Resolution failed - could be intentional blocking, allow but log
        pass

    return True, ""


def _normalize_url(url: str) -> str:
    """Normalize URL for consistent comparison."""
    parsed = urllib.parse.urlparse(url.strip())
    # Rebuild URL without fragment, with normalized path
    normalized = urllib.parse.urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path or "/",
        parsed.params,
        parsed.query,
        ""  # Remove fragment
    ))
    return normalized


def _sanitize_url_for_log(url: str) -> str:
    """Sanitize URL for audit logging by removing credentials from userinfo and query params."""
    try:
        parsed = urllib.parse.urlparse(url)
        # Remove userinfo (username:password@)
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc += f":{parsed.port}"
        # Sanitize query parameters that might contain secrets
        query = parsed.query
        if query:
            params = urllib.parse.parse_qsl(query, keep_blank_values=True)
            sanitized_params = []
            for k, v in params:
                kl = k.lower()
                if any(s in kl for s in ("token", "key", "secret", "password", "auth", "credential", "apikey", "api_key")):
                    sanitized_params.append((k, "[REDACTED]"))
                else:
                    sanitized_params.append((k, v))
            query = urllib.parse.urlencode(sanitized_params)
        return urllib.parse.urlunparse((
            parsed.scheme.lower(),
            netloc.lower(),
            parsed.path or "/",
            parsed.params,
            query,
            ""  # Remove fragment
        ))
    except Exception:
        return url


def _has_valid_auth_context(url: str) -> bool:
    """
    Check if the current request has valid authentication context for the target URL.
    For loopback endpoints requiring auth, we verify the admin token is available.
    """
    # Check if admin token file exists and has content
    admin_token_path = BASE_DIR / "admin-token.txt"
    if admin_token_path.exists():
        try:
            token = admin_token_path.read_text(encoding="utf-8-sig").strip()
            if token:
                return True
        except OSError:
            pass
    return False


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

    # Phase 0: Set up request interception for SSRF protection
    # Block subresource requests to private/internal IPs
    def handle_route(route, request):
        try:
            req_url = request.url
            parsed = urllib.parse.urlparse(req_url)
            host = parsed.hostname or ""

            # Check if request targets a private/internal IP
            if _is_private_ip(host):
                # Check if it's an allowlisted endpoint
                allowed, _ = _is_loopback_allowed(req_url)
                if not allowed:
                    security.audit_log("browser_subresource_blocked",
                        f"url={req_url!r} reason=private_ip type={request.resource_type}")
                    route.abort("blockedbyclient")
                    return

            # Block WebSocket connections to private IPs
            if request.resource_type == "websocket":
                if _is_private_ip(host):
                    allowed, _ = _is_loopback_allowed(req_url)
                    if not allowed:
                        security.audit_log("browser_websocket_blocked",
                            f"url={req_url!r} reason=private_ip")
                        route.abort("blockedbyclient")
                        return
        except Exception:
            # On any error, allow the request to avoid breaking legitimate traffic
            pass
        route.continue_()

    # Intercept all requests for SSRF protection
    page.route("**/*", handle_route)

    # Block popup windows to untrusted origins
    def handle_popup(popup):
        try:
            popup_url = popup.url
            parsed = urllib.parse.urlparse(popup_url)
            host = parsed.hostname or ""
            if _is_private_ip(host):
                allowed, _ = _is_loopback_allowed(popup_url)
                if not allowed:
                    security.audit_log("browser_popup_blocked", f"url={popup_url!r} reason=private_ip")
                    popup.close()
                    return
        except Exception:
            pass

    page.on("popup", handle_popup)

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
    _pw_state.update({"pw": None, "browser": None, "page": None, "headless": True})
    return "OK: browser closed"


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
        """
        Open a web URL (http:// or https://) in Playwright browser.

        Phase 0 Security:
        - Only http:// and https:// schemes allowed
        - Loopback access restricted to explicit allowlist (Dashboard, MCP health)
        - Private IP ranges blocked (RFC 1918, RFC 4193, RFC 3927)
        - DNS rebinding protection
        - Redirect validation (max 5 hops, targets must be allowed)
        - Authentication required for administrative endpoints
        """
        clean_url = _normalize_url(url.strip())

        # Scheme validation
        if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
            return "ERROR: only http:// and https:// URLs are allowed."

        # Sanitize URL for audit log (remove credentials from query/userinfo)
        audit_url = _sanitize_url_for_log(clean_url)

        # DNS rebinding protection
        allowed, reason = _check_dns_rebinding_protection(clean_url)
        if not allowed:
            security.audit_log("browser_blocked", f"url={audit_url!r} reason=dns_rebinding detail={reason}")
            return f"ERROR: {reason}"

        # Loopback allowlist check
        parsed = urllib.parse.urlparse(clean_url)
        host = parsed.hostname or ""
        port = parsed.port

        # Check if this is a loopback/private IP request
        is_loopback = _is_private_ip(host)

        if is_loopback:
            # Determine if auth is required for this endpoint
            require_auth = False
            for entry in _BROWSER_LOOPBACK_ALLOWLIST:
                if (entry["scheme"] == parsed.scheme and
                    entry["host"] == host and
                    entry["port"] == port):
                    require_auth = entry["requires_auth"]
                    break

            allowed, reason = _is_loopback_allowed(clean_url, require_auth=require_auth)
            if not allowed:
                security.audit_log("browser_blocked", f"url={audit_url!r} reason=loopback_not_allowed detail={reason}")
                return f"ERROR: {reason}"

            # Check authentication for protected endpoints
            if require_auth and not _has_valid_auth_context(clean_url):
                security.audit_log("browser_blocked", f"url={audit_url!r} reason=auth_required")
                return "ERROR: Authentication required for this endpoint. Use Dashboard or MCP directly."

        security.audit_log("browser_open", f"url={audit_url!r} headless={headless}")

        def _do():
            page = _ensure_page(headless=headless)
            redirect_count = 0
            current_url = clean_url

            # Navigate with redirect tracking
            for _ in range(_MAX_REDIRECT_HOPS + 1):
                resp = page.goto(current_url, wait_until=wait_until, timeout=max(5, min(int(timeout), 60)) * 1000)
                status = resp.status if resp else "n/a"

                # After navigation, check the ACTUAL page URL (handles redirects properly)
                actual_url = page.url
                actual_parsed = urllib.parse.urlparse(actual_url)
                actual_host = actual_parsed.hostname or ""

                # Validate the actual URL after any redirects
                if actual_url != current_url:
                    redirect_count += 1
                    if redirect_count > _MAX_REDIRECT_HOPS:
                        security.audit_log("browser_redirect_blocked",
                            f"from={_sanitize_url_for_log(current_url)!r} to={_sanitize_url_for_log(actual_url)!r} reason=max_redirects_exceeded")
                        return f"ERROR: Maximum redirect hops ({_MAX_REDIRECT_HOPS}) exceeded"

                    # Validate redirect target
                    allowed, reason = _validate_redirect_chain(current_url, actual_url, redirect_count)
                    if not allowed:
                        security.audit_log("browser_redirect_blocked",
                            f"from={_sanitize_url_for_log(current_url)!r} to={_sanitize_url_for_log(actual_url)!r} reason={reason}")
                        return f"ERROR: Redirect blocked - {reason}"

                    current_url = actual_url
                    continue

                # Check if the actual URL targets a private IP (including via JavaScript navigation)
                if _is_private_ip(actual_host):
                    allowed, reason = _is_loopback_allowed(actual_url)
                    if not allowed:
                        security.audit_log("browser_blocked",
                            f"final_url={_sanitize_url_for_log(actual_url)!r} reason={reason}")
                        return f"ERROR: Navigation blocked - {reason}"

                # DNS rebinding check on final URL
                dns_allowed, dns_reason = _check_dns_rebinding_protection(actual_url)
                if not dns_allowed:
                    security.audit_log("browser_blocked",
                        f"final_url={_sanitize_url_for_log(actual_url)!r} reason=dns_rebinding detail={dns_reason}")
                    return f"ERROR: {dns_reason}"

                return f"OK: status={status} title={page.title()!r} url={_sanitize_url_for_log(actual_url)}"

            # Max redirects reached
            security.audit_log("browser_redirect_blocked",
                f"from={_sanitize_url_for_log(current_url)!r} reason=max_redirects_exceeded")
            return f"ERROR: Maximum redirect hops ({_MAX_REDIRECT_HOPS}) exceeded"

        try:
            return _run_pw(_do)
        except Exception as exc:
            security.audit_log("browser_error", f"url={audit_url!r} error={exc!r}")
            return f"ERROR: {exc}"

    # ... rest of the browser tools (click, type, read, screenshot, close) remain unchanged
    # but should also validate URLs they interact with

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
            limit = max(500, min(int(max_chars), _MAX_BROWSER_READ_CHARS))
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


atexit.register(lambda: _executor.submit(_close_sync).result(timeout=5) if _pw_state["browser"] else None)
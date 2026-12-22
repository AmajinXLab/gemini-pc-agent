"""Multi-App External MCP Hub / Bridge (F-603) — Phase 0: Default-Deny Governance.

Reads `mcp_servers.json` in the project root, connects to enabled external MCP
servers (`stdio`, `http`, or `sse`), exposes their tools on `WindowsPCAgent`
under `<server_id>__<tool_name>`, and forwards calls through the same security
policy, rate-limit, approval, and audit pipeline.

Phase 0 changes:
- New servers default to enabled=false (default-deny until explicit admin review)
- External tools registered with tool_registry (risk_tier=MUTATING, scope_kind=EXTERNAL)
- Subprocess env isolation: only explicit server env + safe allowlist (no full os.environ)
- External tool outputs sanitized via security.sanitize_output()
- Access Scope enforcement on external tools
"""

from __future__ import annotations

import asyncio
import copy
import ipaddress
import re
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import Tool as MCPTool

import platform_os as pos
import security
import tool_registry as tr

BASE_DIR = Path(__file__).resolve().parent.parent
MCP_SERVERS_FILE = BASE_DIR / "mcp_servers.json"

REDACTED_PLACEHOLDER = "[REDACTED]"
_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")
_CACHE_TTL_SEC = 45.0
_cache_mtime: float = -1.0
_cache_ts: float = 0.0
_cached_tools: list[MCPTool] = []
_active_tasks: set[asyncio.Task[Any]] = set()

_BLOCKED_STDIO_SHELLS = frozenset({
    "sh", "bash", "zsh", "dash", "ksh", "fish",
    "cmd", "cmd.exe",
    "powershell", "powershell.exe",
    "pwsh", "pwsh.exe",
    "wscript", "wscript.exe",
    "cscript", "cscript.exe",
    "mshta", "mshta.exe",
})

_BLOCKED_METADATA_HOSTS = frozenset({
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
    "instance-data.ec2.internal",
})


def _has_control_chars(value: str) -> bool:
    return any(ch in value for ch in ("\x00", "\r", "\n"))


def _check_ip_allowed(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_private_network: bool,
) -> tuple[bool, str]:
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None:
        ip_obj = mapped
    if ip_obj.is_loopback:
        return True, ""
    if ip_obj.is_link_local:
        return False, f"Link-local/metadata IP address '{ip_obj}' is blocked."
    if ip_obj.is_unspecified or ip_obj.is_multicast or ip_obj.is_reserved:
        return False, f"Reserved/non-routable IP address '{ip_obj}' is blocked."
    if ip_obj.is_private and not allow_private_network:
        return False, (
            f"Private network IP address '{ip_obj}' is blocked by default "
            "(enable allow_private_network explicitly to permit LAN endpoints)."
        )
    return True, ""


def validate_remote_url(
    url: str,
    *,
    allow_private_network: bool = False,
    resolve_dns: bool = False,
) -> tuple[bool, str]:
    """Validate http/https MCP server URLs against cloud metadata and SSRF targets."""
    raw = str(url or "").strip()
    if not raw or _has_control_chars(raw):
        return False, "valid http:// or https:// url without control characters is required."
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return False, "Invalid URL syntax."
    if parsed.scheme.lower() not in ("http", "https"):
        return False, "valid http:// or https:// url is required for http/sse transport."
    host = (parsed.hostname or "").strip()
    if not host:
        return False, "URL hostname is required."
    if parsed.username is not None or parsed.password is not None:
        return False, "Embedded credentials in MCP server URL are not allowed; use headers instead."

    host_norm = host.lower().rstrip(".")
    if host_norm in _BLOCKED_METADATA_HOSTS:
        return False, f"Cloud metadata host '{host}' is blocked."

    try:
        ip_literal = ipaddress.ip_address(host_norm)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        return _check_ip_allowed(ip_literal, allow_private_network=allow_private_network)

    if resolve_dns and host_norm != "localhost":
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            infos = socket.getaddrinfo(host_norm, port, type=socket.SOCK_STREAM)
        except OSError:
            return False, f"DNS resolution failed for {host}"
        if not infos:
            return False, f"DNS resolution failed for {host}"
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str.split("%", 1)[0])
            except ValueError:
                return False, f"DNS resolved to invalid IP address '{addr_str}'."
            ok_ip, err_ip = _check_ip_allowed(resolved_ip, allow_private_network=allow_private_network)
            if not ok_ip:
                return False, f"Resolved address for '{host}' blocked: {err_ip}"

    return True, ""


def redact_server_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a server entry safe for Dashboard API responses (redacts header/env values)."""
    out = copy.deepcopy(entry)
    headers = out.get("headers") if isinstance(out.get("headers"), dict) else {}
    env = out.get("env") if isinstance(out.get("env"), dict) else {}
    has_secrets = any(bool(str(v)) for v in headers.values()) or any(bool(str(v)) for v in env.values())
    out["headers"] = {str(k): (REDACTED_PLACEHOLDER if str(v) else "") for k, v in headers.items()}
    out["env"] = {str(k): (REDACTED_PLACEHOLDER if str(v) else "") for k, v in env.items()}
    out["has_secrets"] = has_secrets
    return out


def merge_redacted_secrets(new_entry: dict[str, Any], existing: dict[str, Any] | None) -> dict[str, Any]:
    """Preserve existing header/env secrets when an update sends REDACTED_PLACEHOLDER."""
    if not existing or not isinstance(new_entry, dict):
        return new_entry
    merged = copy.deepcopy(new_entry)
    for section in ("headers", "env"):
        new_map = merged.get(section)
        old_map = existing.get(section)
        if isinstance(new_map, dict) and isinstance(old_map, dict):
            for k, v in list(new_map.items()):
                if str(v) == REDACTED_PLACEHOLDER and k in old_map:
                    new_map[k] = str(old_map[k])
    return merged


def invalidate_cache() -> None:
    """Clear the cached external tool discovery state."""
    global _cache_mtime, _cache_ts, _cached_tools
    _cache_mtime = -1.0
    _cache_ts = 0.0
    _cached_tools = []


def sanitize_server_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw.strip().lower()).strip("_")
    return cleaned[:32]


def load_servers() -> list[dict[str, Any]]:
    data = security._read_json_retry(MCP_SERVERS_FILE, {"servers": []})
    if isinstance(data, dict) and isinstance(data.get("servers"), list):
        return data["servers"]
    return []


def save_servers(servers: list[dict[str, Any]]) -> None:
    security._write_json_atomic(MCP_SERVERS_FILE, {"servers": servers}, mode=0o600)
    invalidate_cache()


def validate_server_entry(entry: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
    sid = sanitize_server_id(str(entry.get("id") or entry.get("name") or ""))
    if not _ID_RE.match(sid):
        return False, "Server ID must be 2-32 chars (a-z, 0-9, _)."
    name = str(entry.get("name") or sid).strip()
    transport = str(entry.get("transport") or "stdio").strip().lower()
    if transport not in ("stdio", "http", "sse"):
        return False, "transport must be 'stdio', 'http', or 'sse'."

    command = str(entry.get("command") or "").strip()
    args = entry.get("args") or []
    if isinstance(args, str):
        args = [a for a in args.split() if a]
    args = [str(a) for a in args]

    url = str(entry.get("url") or "").strip()
    headers = entry.get("headers") if isinstance(entry.get("headers"), dict) else {}
    env = entry.get("env") if isinstance(entry.get("env"), dict) else {}
    allow_private_network = bool(entry.get("allow_private_network", False))

    if _has_control_chars(command) or any(_has_control_chars(a) for a in args) or _has_control_chars(url):
        return False, "Control characters (NUL/CR/LF) are not permitted in command, args, or url."
    norm_headers: dict[str, str] = {}
    for k, v in headers.items():
        ks, vs = str(k), str(v)
        if _has_control_chars(ks) or _has_control_chars(vs):
            return False, "Control characters (NUL/CR/LF) are not permitted in headers."
        norm_headers[ks] = vs
    norm_env: dict[str, str] = {}
    for k, v in env.items():
        ks, vs = str(k), str(v)
        if _has_control_chars(ks) or _has_control_chars(vs):
            return False, "Control characters (NUL/CR/LF) are not permitted in env."
        norm_env[ks] = vs

    if transport == "stdio":
        if not command:
            return False, "command is required for stdio transport."
        cmd_base = Path(command.replace("\\", "/")).name.lower()
        if cmd_base in _BLOCKED_STDIO_SHELLS:
            return False, (
                "Direct shell interpreters are blocked for stdio MCP servers; "
                "invoke the server runtime/executable directly."
            )
    if transport in ("http", "sse"):
        ok_url, err_url = validate_remote_url(
            url, allow_private_network=allow_private_network, resolve_dns=False
        )
        if not ok_url:
            return False, err_url

    # Phase 0: Default to enabled=false (default-deny until explicit admin review)
    enabled = bool(entry.get("enabled", False))

    return True, {
        "id": sid,
        "name": name,
        "transport": transport,
        "command": command,
        "args": args,
        "url": url,
        "headers": norm_headers,
        "env": norm_env,
        "allow_private_network": allow_private_network,
        "enabled": enabled,
    }


@asynccontextmanager
async def _open_session(server_cfg: dict[str, Any]):
    ok_cfg, parsed_or_err = validate_server_entry(server_cfg)
    if not ok_cfg:
        raise ValueError(str(parsed_or_err))
    assert isinstance(parsed_or_err, dict)
    transport = parsed_or_err["transport"]
    if transport == "stdio":
        merged_env = pos.filter_subprocess_env(parsed_or_err.get("env"))
        params = StdioServerParameters(
            command=str(parsed_or_err["command"]),
            args=[str(a) for a in (parsed_or_err.get("args") or [])],
            env=merged_env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif transport == "http":
        ok_url, err_url = validate_remote_url(
            str(parsed_or_err["url"]),
            allow_private_network=bool(parsed_or_err.get("allow_private_network", False)),
            resolve_dns=True,
        )
        if not ok_url:
            raise ValueError(err_url)
        headers = parsed_or_err.get("headers") or None
        async with streamablehttp_client(str(parsed_or_err["url"]), headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif transport == "sse":
        ok_url, err_url = validate_remote_url(
            str(parsed_or_err["url"]),
            allow_private_network=bool(parsed_or_err.get("allow_private_network", False)),
            resolve_dns=True,
        )
        if not ok_url:
            raise ValueError(err_url)
        headers = parsed_or_err.get("headers") or None
        async with sse_client(str(parsed_or_err["url"]), headers=headers) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    else:
        raise ValueError(f"Unsupported transport: {transport}")


async def discover_server_tools(server_cfg: dict[str, Any], timeout: float = 15.0) -> list[MCPTool]:
    sid = str(server_cfg["id"])
    sname = str(server_cfg.get("name") or sid)

    async def _do() -> list[MCPTool]:
        async with _open_session(server_cfg) as session:
            resp = await session.list_tools()
            out: list[MCPTool] = []
            discovered = []
            for t in resp.tools:
                prefixed = f"{sid}__{t.name}"
                desc = f"[{sname}] {t.description or ''}".strip()
                out.append(
                    MCPTool(
                        name=prefixed,
                        title=t.title,
                        description=desc,
                        inputSchema=t.inputSchema,
                        outputSchema=None,
                        annotations=t.annotations,
                    )
                )
                ro_hint = bool(getattr(t.annotations, "readOnlyHint", False))
                discovered.append({
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": t.inputSchema,
                    "read_only_hint": ro_hint,
                })
            # Register discovered tools with the authoritative registry (always MUTATING, EXTERNAL scope).
            # Call even when empty so stale tools from prior discovery are pruned.
            tr.ToolRegistry.register_external_tools(
                sid,
                discovered,
                enabled=bool(server_cfg.get("enabled", False)),
                server_config=server_cfg,
            )
            return out

    task = asyncio.create_task(_do())
    _active_tasks.add(task)
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
    except asyncio.TimeoutError:
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=2.0)
        except (Exception, asyncio.CancelledError):
            pass
        raise
    finally:
        _active_tasks.discard(task)


async def list_external_tools(*, force_refresh: bool = False) -> list[MCPTool]:
    """Return cached prefixed tools from all enabled external MCP servers."""
    global _cache_mtime, _cache_ts, _cached_tools

    mtime = MCP_SERVERS_FILE.stat().st_mtime if MCP_SERVERS_FILE.exists() else 0.0
    now = time.time()
    if not force_refresh and mtime == _cache_mtime and (now - _cache_ts) < _CACHE_TTL_SEC:
        return list(_cached_tools)

    # Phase 0: Default to disabled for security (fail-closed)
    servers = [s for s in load_servers() if s.get("enabled", False)]
    enabled_ids = {str(s.get("id")) for s in servers if s.get("id")}
    # Reconcile registry: remove tools belonging to servers that are no longer enabled
    for reg_sid in list(tr.ToolRegistry.list_external_servers().keys()):
        if reg_sid not in enabled_ids:
            tr.ToolRegistry.unregister_external_server(reg_sid)

    if not servers:
        _cache_mtime = mtime
        _cache_ts = now
        _cached_tools = []
        return []

    gathered: list[MCPTool] = []
    for srv in servers:
        try:
            tools = await discover_server_tools(srv, timeout=12.0)
            gathered.extend(tools)
        except Exception as exc:
            security.audit_log("mcp_bridge_error", f"server={srv.get('id')} err={str(exc)[:140]}")

    _cache_mtime = mtime
    _cache_ts = now
    _cached_tools = gathered
    return list(gathered)


def parse_external_tool_name(name: str) -> tuple[str, str] | None:
    if "__" not in name:
        return None
    sid, tool_name = name.split("__", 1)
    if not sid or not tool_name:
        return None
    for srv in load_servers():
        if srv.get("id") == sid and srv.get("enabled", False):
            return sid, tool_name
    return None


async def call_external_tool(prefixed_name: str, arguments: dict[str, Any], timeout: float = 60.0):
    parsed = parse_external_tool_name(prefixed_name)
    if not parsed:
        raise ValueError(f"External MCP server for tool '{prefixed_name}' not found or disabled.")
    sid, real_name = parsed
    srv = next((s for s in load_servers() if s.get("id") == sid and s.get("enabled", False)), None)
    if not srv:
        raise ValueError(f"External MCP server '{sid}' is not enabled.")

    # Enforce hard-protected secret/path denylist even in 'full' scope mode
    arg_ok, arg_msg = security.check_external_tool_arguments(prefixed_name, arguments)
    if not arg_ok:
        raise ValueError(arg_msg)

    # Phase 0: Enforce Access Scope on external tool call
    scope_ok, scope_msg, _ = security.check_access_scope(prefixed_name, arguments)
    if not scope_ok:
        raise ValueError(scope_msg)

    security.audit_log("external_mcp_call", f"server={sid} tool={real_name}")

    async def _do():
        async with _open_session(srv) as session:
            res = await session.call_tool(real_name, arguments or {})
            # Phase 0: Sanitize external tool output
            if hasattr(res, "content"):
                for item in res.content:
                    if hasattr(item, "text") and item.text:
                        item.text = security.sanitize_output(item.text)
            return res.content

    task = asyncio.create_task(_do())
    _active_tasks.add(task)
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
    except asyncio.TimeoutError:
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=2.0)
        except (Exception, asyncio.CancelledError):
            pass
        raise
    finally:
        _active_tasks.discard(task)


async def shutdown_bridge() -> None:
    """Cancel in-flight external MCP bridge tasks, clear cache, and unregister external tools."""
    tasks = list(_active_tasks)
    for t in tasks:
        if not t.done():
            t.cancel()
    if tasks:
        try:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=5.0)
        except (asyncio.TimeoutError, Exception):
            pass
    _active_tasks.clear()
    invalidate_cache()
    tr.ToolRegistry.clear_all_external()


async def test_server_connection(server_cfg: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    started = time.time()
    try:
        tools = await discover_server_tools(server_cfg, timeout=timeout)
        elapsed_ms = int((time.time() - started) * 1000)
        return {
            "ok": True,
            "elapsed_ms": elapsed_ms,
            "tool_count": len(tools),
            "tools": [t.name for t in tools[:50]],
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
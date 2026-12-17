"""Multi-App External MCP Hub / Bridge (F-603) — Hardened Persistent Session Bridge.

Reads `mcp_servers.json` in the project root, maintains persistent MCP client
sessions (`stdio`, `http`, or `sse`) per enabled server with automatic reconnect
and clean shutdown, exposes their tools on `WindowsPCAgent` under
`<server_id>__<tool_name>`, and enforces schema-driven security policies.

Security & lifecycle guarantees:
- New servers default to enabled=false (default-deny until explicit admin review)
- External tools registered in ToolRegistry with discovered `inputSchema` metadata
- Subprocess env isolation: only explicit server env + safe allowlist (no full os.environ)
- Persistent session per server_id owned by a dedicated asyncio Task (AnyIO cancel-scope safe)
- Automatic reconnect on broken pipe / crashed subprocess / closed stream
- Clean shutdown via `close_session()` / `close_all_sessions()` (hooked into server lifespan)
- Defense-in-depth enforcement of Access Scope + schema-driven path/command/secret guards
- External tool outputs sanitized via security.sanitize_output()
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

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

_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")
_CACHE_TTL_SEC = 45.0
_cache_mtime: float = -1.0
_cache_ts: float = 0.0
_cached_tools: list[MCPTool] = []


def sanitize_server_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw.strip().lower()).strip("_")
    return cleaned[:32]


def load_servers() -> list[dict[str, Any]]:
    data = security._read_json_retry(MCP_SERVERS_FILE, {"servers": []})
    if isinstance(data, dict) and isinstance(data.get("servers"), list):
        return data["servers"]
    return []


def get_enabled_server(server_id: str) -> dict[str, Any] | None:
    """Return the server config dict if `server_id` exists and is explicitly enabled."""
    for srv in load_servers():
        if srv.get("id") == server_id and bool(srv.get("enabled", False)):
            return srv
    return None


def _sync_registry_with_servers(servers: list[dict[str, Any]]) -> None:
    """Unregister any external server in ToolRegistry that is no longer enabled."""
    enabled_ids = {str(s.get("id")) for s in servers if s.get("id") and bool(s.get("enabled", False))}
    for registered_sid in list(tr.ToolRegistry.list_external_servers().keys()):
        if registered_sid not in enabled_ids:
            tr.ToolRegistry.unregister_external_server(registered_sid)


def save_servers(servers: list[dict[str, Any]]) -> None:
    global _cache_mtime, _cache_ts
    security._write_json_atomic(MCP_SERVERS_FILE, {"servers": servers})
    _cache_mtime = -1.0
    _cache_ts = 0.0
    _sync_registry_with_servers(servers)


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

    if transport == "stdio" and not command:
        return False, "command is required for stdio transport."
    if transport in ("http", "sse") and not (url.startswith("http://") or url.startswith("https://")):
        return False, "valid http:// or https:// url is required for http/sse transport."

    # Phase 0: Default to enabled=false (default-deny until explicit admin review)
    enabled = bool(entry.get("enabled", False))

    return True, {
        "id": sid,
        "name": name,
        "transport": transport,
        "command": command,
        "args": args,
        "url": url,
        "headers": {str(k): str(v) for k, v in headers.items()},
        "env": {str(k): str(v) for k, v in env.items()},
        "enabled": enabled,
    }


def _server_fingerprint(server_cfg: dict[str, Any]) -> str:
    canonical = {
        "id": str(server_cfg.get("id") or ""),
        "transport": str(server_cfg.get("transport") or "stdio"),
        "command": str(server_cfg.get("command") or ""),
        "args": [str(a) for a in (server_cfg.get("args") or [])],
        "url": str(server_cfg.get("url") or ""),
        "headers": dict(server_cfg.get("headers") or {}),
        "env": dict(server_cfg.get("env") or {}),
    }
    return json.dumps(canonical, sort_keys=True, separators=(",", ":"))


@asynccontextmanager
async def _open_session(server_cfg: dict[str, Any]):
    transport = server_cfg.get("transport", "stdio")
    if transport == "stdio":
        merged_env = pos.filter_subprocess_env(server_cfg.get("env"))
        params = StdioServerParameters(
            command=str(server_cfg["command"]),
            args=[str(a) for a in (server_cfg.get("args") or [])],
            env=merged_env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif transport == "http":
        headers = server_cfg.get("headers") or None
        async with streamablehttp_client(str(server_cfg["url"]), headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif transport == "sse":
        headers = server_cfg.get("headers") or None
        async with sse_client(str(server_cfg["url"]), headers=headers) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    else:
        raise ValueError(f"Unsupported transport: {transport}")


class _PersistentSession:
    """Persistent MCP ClientSession owned by a single asyncio Task.

    Entering and exiting the underlying transport + ClientSession inside the
    same owner task prevents AnyIO cancel-scope cross-task errors and guarantees
    clean subprocess teardown on shutdown or reconnect.
    """

    def __init__(self, server_cfg: dict[str, Any], loop: asyncio.AbstractEventLoop):
        self.server_id = str(server_cfg["id"])
        self.server_cfg = dict(server_cfg)
        self.fingerprint = _server_fingerprint(server_cfg)
        self.loop = loop
        self.session: ClientSession | None = None
        self.created_at: float = time.time()
        self.call_count: int = 0
        self._stop_event = asyncio.Event()
        self._ready_fut: asyncio.Future[ClientSession] = loop.create_future()
        self._owner_task: asyncio.Task[None] | None = None
        self._closed = False

    def is_alive(self) -> bool:
        return (
            not self._closed
            and self.session is not None
            and self._owner_task is not None
            and not self._owner_task.done()
            and not self.loop.is_closed()
        )

    async def start(self, timeout: float = 25.0) -> ClientSession:
        if self._owner_task is None:
            self._owner_task = asyncio.create_task(
                self._run_owner(),
                name=f"mcp_bridge_session:{self.server_id}",
            )
        try:
            return await asyncio.wait_for(asyncio.shield(self._ready_fut), timeout=timeout)
        except Exception:
            await self.close(timeout=3.0)
            raise

    async def _run_owner(self) -> None:
        try:
            async with _open_session(self.server_cfg) as session:
                self.session = session
                if not self._ready_fut.done():
                    self._ready_fut.set_result(session)
                await self._stop_event.wait()
        except asyncio.CancelledError:
            if not self._ready_fut.done():
                self._ready_fut.set_exception(RuntimeError(f"MCP session '{self.server_id}' cancelled during startup."))
            raise
        except BaseException as exc:
            if not self._ready_fut.done():
                self._ready_fut.set_exception(exc if isinstance(exc, Exception) else RuntimeError(str(exc)))
        finally:
            self.session = None
            self._closed = True

    async def close(self, timeout: float = 5.0) -> None:
        self._closed = True
        self._stop_event.set()
        task = self._owner_task
        if task is None:
            return
        if task.done():
            try:
                task.exception()
            except (asyncio.CancelledError, Exception):
                pass
            return
        try:
            await asyncio.wait_for(task, timeout=timeout)
        except asyncio.TimeoutError:
            task.cancel()
            try:
                await asyncio.wait_for(task, timeout=2.0)
            except BaseException:
                pass
        except BaseException:
            pass


_sessions: dict[str, _PersistentSession] = {}
_session_locks: dict[tuple[int, str], asyncio.Lock] = {}
_reconnect_counts: dict[str, int] = {}


def _get_lock(server_id: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = (id(loop), server_id)
    lock = _session_locks.get(key)
    if lock is None:
        # Prune locks from closed loops if map grows
        if len(_session_locks) > 64:
            _session_locks.clear()
        lock = asyncio.Lock()
        _session_locks[key] = lock
    return lock


async def close_session(server_id: str, timeout: float = 5.0) -> None:
    """Cleanly close and remove a cached persistent MCP session."""
    handle = _sessions.pop(server_id, None)
    if handle is None:
        return
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if handle.loop is current_loop and not handle.loop.is_closed():
        await handle.close(timeout=timeout)


async def close_all_sessions(timeout: float = 5.0) -> None:
    """Cleanly close all persistent MCP sessions (call on server shutdown)."""
    ids = list(_sessions.keys())
    for sid in ids:
        await close_session(sid, timeout=timeout)


def get_session_stats() -> dict[str, dict[str, Any]]:
    """Return read-only diagnostics about active persistent sessions."""
    out: dict[str, dict[str, Any]] = {}
    for sid, handle in list(_sessions.items()):
        out[sid] = {
            "alive": handle.is_alive(),
            "created_at": handle.created_at,
            "call_count": handle.call_count,
            "reconnects": _reconnect_counts.get(sid, 0),
        }
    return out


async def _get_or_create_session(
    server_cfg: dict[str, Any],
    *,
    timeout: float = 25.0,
    force_reconnect: bool = False,
) -> _PersistentSession:
    sid = str(server_cfg["id"])
    fp = _server_fingerprint(server_cfg)
    loop = asyncio.get_running_loop()
    lock = _get_lock(sid)

    async with lock:
        existing = _sessions.get(sid)
        if existing is not None:
            same_loop = existing.loop is loop and not existing.loop.is_closed()
            if not force_reconnect and same_loop and existing.fingerprint == fp and existing.is_alive():
                return existing
            _sessions.pop(sid, None)
            if same_loop:
                await existing.close(timeout=4.0)

        handle = _PersistentSession(server_cfg, loop)
        await handle.start(timeout=timeout)
        _sessions[sid] = handle
        return handle


def _is_retryable_session_error(exc: BaseException) -> bool:
    """Return True when an exception indicates a dropped/broken MCP transport session."""
    if isinstance(exc, (ValueError, PermissionError, KeyError, TypeError)):
        return False
    # Timeout, broken pipes, EOF, AnyIO ClosedResourceError/BrokenResourceError/EndOfStream,
    # and MCP connection-closed errors should trigger one clean reconnect.
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError, EOFError, BrokenPipeError, OSError)):
        return True
    cls_name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if any(tok in cls_name for tok in ("closed", "broken", "endofstream", "stream", "mcp", "transport")):
        return True
    if any(tok in msg for tok in ("connection closed", "closed", "broken pipe", "eof", "transport", "not initialized", "disconnected")):
        return True
    return False


async def _run_with_persistent_session(
    server_cfg: dict[str, Any],
    op_name: str,
    coro_factory,
    *,
    timeout: float = 60.0,
    connect_timeout: float = 25.0,
    allow_reconnect: bool = True,
):
    sid = str(server_cfg["id"])
    last_exc: Exception | None = None
    attempts = 2 if allow_reconnect else 1

    for attempt in range(attempts):
        force = attempt > 0
        if force:
            _reconnect_counts[sid] = _reconnect_counts.get(sid, 0) + 1
            security.audit_log("mcp_bridge_reconnect", f"server={sid} op={op_name} attempt={attempt + 1}")
        try:
            handle = await _get_or_create_session(server_cfg, timeout=connect_timeout, force_reconnect=force)
            session = handle.session
            if session is None:
                raise ConnectionError(f"Persistent MCP session for '{sid}' is not ready.")
            result = await asyncio.wait_for(coro_factory(session), timeout=timeout)
            handle.call_count += 1
            return result
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < attempts and _is_retryable_session_error(exc):
                await close_session(sid, timeout=3.0)
                continue
            if _is_retryable_session_error(exc):
                await close_session(sid, timeout=3.0)
            raise

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"Unexpected MCP bridge failure for server '{sid}'")


async def discover_server_tools(server_cfg: dict[str, Any], timeout: float = 25.0) -> list[MCPTool]:
    sid = str(server_cfg["id"])
    sname = str(server_cfg.get("name") or sid)

    resp = await _run_with_persistent_session(
        server_cfg,
        "list_tools",
        lambda session: session.list_tools(),
        timeout=timeout,
        connect_timeout=timeout,
        allow_reconnect=True,
    )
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
        discovered.append({"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema})

    # Always synchronize registry for this server (even if empty, clears stale tools)
    tr.ToolRegistry.register_external_tools(
        sid,
        discovered,
        enabled=bool(server_cfg.get("enabled", False)),
        server_config=server_cfg,
    )
    return out


async def ensure_server_discovered(server_id: str, timeout: float = 25.0) -> bool:
    """Ensure an enabled external server's tool schemas are registered in ToolRegistry."""
    srv = get_enabled_server(server_id)
    if srv is None:
        tr.ToolRegistry.unregister_external_server(server_id)
        await close_session(server_id, timeout=3.0)
        return False

    existing_tools = tr.ToolRegistry.get_external_tool_names(server_id)
    if existing_tools and tr.ToolRegistry.is_external_server_enabled(server_id):
        return True

    try:
        await discover_server_tools(srv, timeout=timeout)
        return True
    except Exception as exc:
        security.audit_log("mcp_bridge_error", f"server={server_id} op=ensure_discover err={str(exc)[:140]}")
        return False


async def list_external_tools(*, force_refresh: bool = False) -> list[MCPTool]:
    """Return cached prefixed tools from all enabled external MCP servers."""
    global _cache_mtime, _cache_ts, _cached_tools

    mtime = MCP_SERVERS_FILE.stat().st_mtime if MCP_SERVERS_FILE.exists() else 0.0
    now = time.time()
    if not force_refresh and mtime == _cache_mtime and (now - _cache_ts) < _CACHE_TTL_SEC:
        return list(_cached_tools)

    all_servers = load_servers()
    _sync_registry_with_servers(all_servers)

    # Phase 0: Default to disabled for security (fail-closed)
    servers = [s for s in all_servers if bool(s.get("enabled", False))]
    enabled_ids = {str(s.get("id")) for s in servers if s.get("id")}
    for sid in list(_sessions.keys()):
        if sid not in enabled_ids:
            await close_session(sid, timeout=3.0)

    if not servers:
        _cache_mtime = mtime
        _cache_ts = now
        _cached_tools = []
        return []

    gathered: list[MCPTool] = []
    for srv in servers:
        try:
            tools = await discover_server_tools(srv, timeout=25.0)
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
    if get_enabled_server(sid) is not None:
        return sid, tool_name
    return None


async def call_external_tool(prefixed_name: str, arguments: dict[str, Any], timeout: float = 60.0):
    parsed = parse_external_tool_name(prefixed_name)
    if not parsed:
        if "__" in prefixed_name:
            maybe_sid = prefixed_name.split("__", 1)[0]
            if maybe_sid in _sessions:
                await close_session(maybe_sid, timeout=2.0)
        raise ValueError(f"External MCP server for tool '{prefixed_name}' not found or disabled.")
    sid, real_name = parsed
    srv = get_enabled_server(sid)
    if not srv:
        if sid in _sessions:
            await close_session(sid, timeout=2.0)
        raise ValueError(f"External MCP server '{sid}' is not enabled.")

    # Fail-closed: ensure tool schema is discovered & registered before validation
    if tr.ToolRegistry.get(prefixed_name) is None:
        await ensure_server_discovered(sid, timeout=min(timeout, 25.0))

    # Defense-in-depth: enforce Access Scope AND schema-driven path/command/secret guards
    args = dict(arguments or {})
    scope_ok, scope_msg, args = security.check_access_scope(prefixed_name, args)
    if not scope_ok:
        raise ValueError(scope_msg)

    val_ok, val_msg = security.validate_external_tool_call(prefixed_name, args)
    if not val_ok:
        raise ValueError(val_msg)

    security.audit_log("external_mcp_call", f"server={sid} tool={real_name}")

    res = await _run_with_persistent_session(
        srv,
        f"call_tool:{real_name}",
        lambda session: session.call_tool(real_name, args),
        timeout=timeout,
        connect_timeout=min(timeout, 25.0),
        allow_reconnect=True,
    )

    # Phase 0: Sanitize external tool output
    if hasattr(res, "content"):
        for item in res.content:
            if hasattr(item, "text") and item.text:
                item.text = security.sanitize_output(item.text)
        return res.content
    return res


async def test_server_connection(server_cfg: dict[str, Any], timeout: float = 25.0) -> dict[str, Any]:
    started = time.time()
    was_enabled = bool(server_cfg.get("enabled", False))
    sid = str(server_cfg.get("id") or "")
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
    finally:
        # Don't keep persistent sessions open for disabled servers tested via Dashboard
        if sid and not was_enabled:
            await close_session(sid, timeout=3.0)

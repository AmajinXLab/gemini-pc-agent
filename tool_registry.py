"""
Authoritative Tool Registry for Gemini PC Agent (Phase 0 Security Hardening).

Provides a single source of truth for ALL tools (built-in + external MCP) with:
- Explicit risk_tier: "read_only" | "mutating" | "destructive"
- Scope metadata: scope_kind, path_args, mutates_state
- Source tracking: "builtin" | "external_mcp"
- Fail-closed lookup: unknown/unregistered tools evaluate to DENY
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
import threading
from typing import Any


_EXACT_PATH_PARAM_NAMES = {
    "path",
    "paths",
    "file_path",
    "filepath",
    "file",
    "files",
    "source",
    "src",
    "destination",
    "dest",
    "dst",
    "dir",
    "directory",
    "folder",
    "root",
    "cwd",
    "workdir",
    "working_directory",
    "filename",
    "file_name",
    "outputpath",
    "output_path",
    "inputpath",
    "input_path",
    "target_path",
    "sourcepdfpath",
    "source_pdf_path",
}

_PATH_PARAM_SUFFIXES = (
    "_path",
    "path",
    "_paths",
    "paths",
    "_file",
    "_files",
    "_dir",
    "_directory",
    "_folder",
)

_NON_PATH_PARAM_NAMES = {
    "filepattern",
    "file_pattern",
    "glob",
    "pattern",
    "searchtype",
    "search_type",
}

_EXACT_COMMAND_PARAM_NAMES = {
    "command",
    "cmd",
    "shell_command",
    "cmdline",
    "script",
    "exec",
}

_URL_FLAG_PARAM_NAMES = {
    "isurl",
    "is_url",
    "as_url",
    "fetch_url",
}

_PROCESS_TOOL_TOKENS = {"process", "shell", "exec", "command", "terminal", "repl", "session"}
_MOVE_TOOL_TOKENS = {"move", "rename", "mv"}
_DELETE_TOOL_TOKENS = {"delete", "remove", "unlink", "rmdir", "rm", "purge"}
_WRITE_TOOL_TOKENS = {
    "write",
    "edit",
    "patch",
    "replace",
    "append",
    "update",
    "modify",
    "save",
    "insert",
    "overwrite",
    "truncate",
}
_DESTRUCTIVE_PROCESS_TOKENS = {"kill", "terminate", "force"}


def _tokenize_tool_name(raw_name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(raw_name or ""))
    return {tok.lower() for tok in re.split(r"[^A-Za-z0-9]+", spaced) if tok}


def _is_path_param_name(prop_name: str, prop_schema: dict[str, Any] | None = None) -> bool:
    low = prop_name.strip().lower()
    if not low or low in _NON_PATH_PARAM_NAMES:
        return False
    if low in _EXACT_PATH_PARAM_NAMES:
        return True
    if any(low.endswith(suf) for suf in _PATH_PARAM_SUFFIXES):
        # Avoid false positives on purely numeric/boolean fields
        if isinstance(prop_schema, dict):
            ptype = prop_schema.get("type")
            if ptype in ("boolean", "integer", "number"):
                return False
        return True
    if isinstance(prop_schema, dict):
        fmt = str(prop_schema.get("format") or "").strip().lower()
        if fmt in ("path", "file-path", "filepath"):
            return True
    return False


def _collect_nested_path_keys(schema: Any, *, depth: int = 0, out: list[str] | None = None) -> list[str]:
    if out is None:
        out = []
    if depth > 6 or not isinstance(schema, dict):
        return out
    props = schema.get("properties")
    if isinstance(props, dict):
        for k, v in props.items():
            if depth > 0 and _is_path_param_name(str(k), v if isinstance(v, dict) else None):
                if str(k) not in out:
                    out.append(str(k))
            _collect_nested_path_keys(v, depth=depth + 1, out=out)
    for branch_key in ("items", "additionalProperties"):
        branch = schema.get(branch_key)
        if isinstance(branch, dict):
            _collect_nested_path_keys(branch, depth=depth + 1, out=out)
    for combo_key in ("anyOf", "oneOf", "allOf"):
        combo = schema.get(combo_key)
        if isinstance(combo, list):
            for sub in combo:
                _collect_nested_path_keys(sub, depth=depth + 1, out=out)
    return out


def analyze_external_tool_schema(
    raw_tool_name: str,
    input_schema: dict[str, Any] | None,
    description: str = "",
) -> dict[str, Any]:
    """Derive path/command/URL-flag/undo metadata strictly from a tool's MCP inputSchema."""
    has_schema = isinstance(input_schema, dict) and (
        isinstance(input_schema.get("properties"), dict) or input_schema.get("type") == "object"
    )
    props = input_schema.get("properties") if isinstance(input_schema, dict) and isinstance(input_schema.get("properties"), dict) else {}
    required_raw = input_schema.get("required") if isinstance(input_schema, dict) and isinstance(input_schema.get("required"), list) else []
    required_args = tuple(str(r) for r in required_raw if isinstance(r, str))

    schema_properties = tuple(str(k) for k in props.keys())
    props_lower = {str(k).lower(): str(k) for k in props.keys()}
    tokens = _tokenize_tool_name(raw_tool_name)

    path_args: list[str] = []
    command_args: list[str] = []
    url_flag_args: list[str] = []

    for prop_name, prop_schema in props.items():
        pname = str(prop_name)
        plow = pname.lower()
        pschema = prop_schema if isinstance(prop_schema, dict) else None

        if plow in _URL_FLAG_PARAM_NAMES:
            url_flag_args.append(pname)
            continue

        if _is_path_param_name(pname, pschema):
            path_args.append(pname)

        if plow in _EXACT_COMMAND_PARAM_NAMES:
            command_args.append(pname)
        elif plow == "input" and ("pid" in props_lower or bool(tokens & _PROCESS_TOOL_TOKENS)):
            command_args.append(pname)

    nested_path_keys = [
        k for k in _collect_nested_path_keys(input_schema) if k not in path_args
    ] if has_schema else []

    # Undo & mutation classification from tool semantics + schema path/command parameters
    undo_kind = ""
    mutates_state = False
    risk_tier = RiskTier.MUTATING

    has_any_path = bool(path_args or nested_path_keys)
    if (tokens & _MOVE_TOOL_TOKENS) and len(path_args) >= 2:
        undo_kind = "move_path"
        mutates_state = True
        risk_tier = RiskTier.DESTRUCTIVE
    elif (tokens & _DELETE_TOOL_TOKENS) and has_any_path:
        undo_kind = "delete_path"
        mutates_state = True
        risk_tier = RiskTier.DESTRUCTIVE
    elif (tokens & _WRITE_TOOL_TOKENS) and has_any_path:
        undo_kind = "write_file"
        mutates_state = True
        risk_tier = RiskTier.MUTATING
    elif command_args or (tokens & _DESTRUCTIVE_PROCESS_TOKENS):
        mutates_state = True
        risk_tier = RiskTier.DESTRUCTIVE if (tokens & _DESTRUCTIVE_PROCESS_TOKENS) else RiskTier.MUTATING
    elif tokens & {"create", "mkdir", "set", "start", "stop", "interact"}:
        mutates_state = True
        risk_tier = RiskTier.MUTATING

    return {
        "has_input_schema": has_schema,
        "schema_properties": schema_properties,
        "required_args": required_args,
        "path_args": tuple(path_args),
        "nested_path_keys": tuple(nested_path_keys),
        "command_args": tuple(command_args),
        "url_flag_args": tuple(url_flag_args),
        "undo_kind": undo_kind,
        "mutates_state": mutates_state,
        "risk_tier": risk_tier,
    }


class RiskTier(str, Enum):
    """Tool risk classification — used by read_only profile and policy presets."""
    READ_ONLY = "read_only"
    MUTATING = "mutating"
    DESTRUCTIVE = "destructive"


class ScopeKind(str, Enum):
    """Access Scope enforcement category for the tool."""
    NONE = "none"                    # No path/scope checks (pure metadata)
    FILE = "file"                    # File path arguments checked against allowed_projects
    SHELL = "shell"                  # Shell cwd + command path escape checks
    APP = "app"                      # App/window title checked against allowed_apps
    GUI = "gui"                      # GUI automation (UIA, mouse, keyboard, screenshot)
    NETWORK = "network"              # Network/browser tools (loopback allowed per config)
    EXTERNAL = "external"            # External MCP tools (governed by external MCP policy)


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Immutable specification for a single tool."""
    name: str
    category: str
    risk_tier: RiskTier
    scope_kind: ScopeKind
    path_args: tuple[str, ...] = field(default_factory=tuple)  # Argument names that are filesystem paths
    mutates_state: bool = False      # Whether the tool mutates persistent state (config, files, memory, etc.)
    source: str = "builtin"          # "builtin" or "external_mcp"
    external_server_id: str | None = None  # For external MCP tools: the server ID prefix
    read_only_hint: bool = True      # Back-compat: matches ToolAnnotations.readOnlyHint
    external_tool_name: str | None = None
    command_args: tuple[str, ...] = field(default_factory=tuple)
    url_flag_args: tuple[str, ...] = field(default_factory=tuple)
    nested_path_keys: tuple[str, ...] = field(default_factory=tuple)
    schema_properties: tuple[str, ...] = field(default_factory=tuple)
    required_args: tuple[str, ...] = field(default_factory=tuple)
    has_input_schema: bool = False
    undo_kind: str = ""              # "", "write_file", "delete_path", "move_path"


class ToolRegistry:
    """
    Authoritative registry of all tools known to the agent.

    - Thread-safe registration and lookup
    - Fail-closed: any tool not registered evaluates to DENY
    - External MCP tools are registered dynamically via register_external_tools()
    - Built-in tools are registered at module import (see _register_builtins())
    """

    _lock = threading.RLock()
    _tools: dict[str, ToolSpec] = {}
    _external_servers: dict[str, dict[str, Any]] = {}  # server_id -> {enabled, config, ...}

    @classmethod
    def _register_builtins(cls) -> None:
        """Register all 62 built-in tools with explicit risk tiers and scope metadata."""
        builtins: list[ToolSpec] = [
            # System tools
            ToolSpec("get_system_info", "System", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("list_processes", "System", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("get_battery_info", "System", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("kill_process", "System", RiskTier.DESTRUCTIVE, ScopeKind.NONE, mutates_state=True, read_only_hint=False),
            ToolSpec("open_application", "System", RiskTier.MUTATING, ScopeKind.APP, path_args=("target",), mutates_state=False, read_only_hint=False),
            ToolSpec("set_volume", "System", RiskTier.MUTATING, ScopeKind.NONE, mutates_state=True, read_only_hint=False),
            ToolSpec("lock_screen", "System", RiskTier.DESTRUCTIVE, ScopeKind.NONE, mutates_state=True, read_only_hint=False),
            ToolSpec("prevent_sleep", "System", RiskTier.MUTATING, ScopeKind.NONE, mutates_state=True, read_only_hint=False),

            # File tools
            ToolSpec("read_file", "File", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("path",), read_only_hint=True),
            ToolSpec("write_file", "File", RiskTier.MUTATING, ScopeKind.FILE, path_args=("path",), mutates_state=True, read_only_hint=False),
            ToolSpec("write_template_file", "File", RiskTier.MUTATING, ScopeKind.FILE, path_args=("path",), mutates_state=True, read_only_hint=False),
            ToolSpec("edit_file", "File", RiskTier.MUTATING, ScopeKind.FILE, path_args=("path",), mutates_state=True, read_only_hint=False),
            ToolSpec("list_directory", "File", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("path",), read_only_hint=True),
            ToolSpec("search_files", "File", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("root",), read_only_hint=True),
            ToolSpec("delete_path", "File", RiskTier.DESTRUCTIVE, ScopeKind.FILE, path_args=("path",), mutates_state=True, read_only_hint=False),
            ToolSpec("move_path", "File", RiskTier.DESTRUCTIVE, ScopeKind.FILE, path_args=("source", "destination"), mutates_state=True, read_only_hint=False),
            ToolSpec("read_image", "File", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("path",), read_only_hint=True),

            # Shell / Job tools
            ToolSpec("run_command", "Shell", RiskTier.DESTRUCTIVE, ScopeKind.SHELL, path_args=("cwd",), mutates_state=True, read_only_hint=False),
            ToolSpec("start_job", "Shell", RiskTier.MUTATING, ScopeKind.SHELL, path_args=("cwd",), mutates_state=True, read_only_hint=False),
            ToolSpec("get_job_output", "Shell", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("list_jobs", "Shell", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("stop_job", "Shell", RiskTier.MUTATING, ScopeKind.NONE, mutates_state=True, read_only_hint=False),

            # Screen / Window tools
            ToolSpec("take_screenshot", "Screen", RiskTier.READ_ONLY, ScopeKind.GUI, path_args=("window_title",), read_only_hint=True),
            ToolSpec("get_screen_info", "Screen", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("list_windows", "Window", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("focus_window", "Window", RiskTier.MUTATING, ScopeKind.APP, path_args=("title_filter",), read_only_hint=False),
            ToolSpec("close_window", "Window", RiskTier.MUTATING, ScopeKind.APP, path_args=("title_filter",), read_only_hint=False),
            ToolSpec("wait_for_window", "Window", RiskTier.READ_ONLY, ScopeKind.APP, path_args=("title_filter",), read_only_hint=True),
            ToolSpec("resize_move_window", "Window", RiskTier.MUTATING, ScopeKind.APP, path_args=("title_filter",), read_only_hint=False),
            ToolSpec("set_window_state", "Window", RiskTier.MUTATING, ScopeKind.APP, path_args=("title_filter",), read_only_hint=False),

            # Mouse / Keyboard / Input
            ToolSpec("mouse_move", "Mouse", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("mouse_click", "Mouse", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("mouse_drag", "Mouse", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("mouse_scroll", "Mouse", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("type_text", "Keyboard", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("press_key", "Keyboard", RiskTier.MUTATING, ScopeKind.GUI, read_only_hint=False),
            ToolSpec("clipboard", "Keyboard", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),  # read-only by default; write variant is separate

            # GUI / UIA
            ToolSpec("inspect_ui", "GUI / UIA", RiskTier.READ_ONLY, ScopeKind.GUI, path_args=("window_title",), read_only_hint=True),
            ToolSpec("click_element", "GUI / UIA", RiskTier.MUTATING, ScopeKind.GUI, path_args=("window_title",), mutates_state=True, read_only_hint=False),
            ToolSpec("sleep_seconds", "Window", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),

            # Productivity
            ToolSpec("notify_user", "Productivity", RiskTier.MUTATING, ScopeKind.NONE, mutates_state=True, read_only_hint=False),
            ToolSpec("memory_read", "Productivity", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=(), mutates_state=False, read_only_hint=True),
            ToolSpec("memory_write", "Productivity", RiskTier.MUTATING, ScopeKind.FILE, path_args=(), mutates_state=True, read_only_hint=False),
            ToolSpec("clipboard_history", "Keyboard", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("clipboard_image", "Keyboard", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),

            # Browser (Playwright)
            ToolSpec("browser_open", "Browser", RiskTier.MUTATING, ScopeKind.NETWORK, path_args=(), mutates_state=False, read_only_hint=False),
            ToolSpec("browser_click", "Browser", RiskTier.MUTATING, ScopeKind.NETWORK, read_only_hint=False),
            ToolSpec("browser_type", "Browser", RiskTier.MUTATING, ScopeKind.NETWORK, read_only_hint=False),
            ToolSpec("browser_read", "Browser", RiskTier.READ_ONLY, ScopeKind.NETWORK, read_only_hint=True),
            ToolSpec("browser_screenshot", "Browser", RiskTier.READ_ONLY, ScopeKind.NETWORK, path_args=(), read_only_hint=True),
            ToolSpec("browser_close", "Browser", RiskTier.MUTATING, ScopeKind.NETWORK, read_only_hint=False),

            # Git
            ToolSpec("git_status", "Git", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("repo_path",), read_only_hint=True),
            ToolSpec("git_diff", "Git", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("repo_path",), read_only_hint=True),
            ToolSpec("git_branch", "Git", RiskTier.MUTATING, ScopeKind.FILE, path_args=("repo_path",), mutates_state=True, read_only_hint=False),
            ToolSpec("git_commit", "Git", RiskTier.MUTATING, ScopeKind.FILE, path_args=("repo_path",), mutates_state=True, read_only_hint=False),

            # Obsidian
            ToolSpec("obsidian_list", "Obsidian", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("path",), read_only_hint=True),
            ToolSpec("obsidian_search", "Obsidian", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("query",), read_only_hint=True),
            ToolSpec("obsidian_read", "Obsidian", RiskTier.READ_ONLY, ScopeKind.FILE, path_args=("path",), read_only_hint=True),
            ToolSpec("obsidian_write", "Obsidian", RiskTier.MUTATING, ScopeKind.FILE, path_args=("path",), mutates_state=True, read_only_hint=False),

            # Context / Prompts
            ToolSpec("agent_bootstrap", "Context", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("prompt_list", "Context", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),
            ToolSpec("prompt_get", "Context", RiskTier.READ_ONLY, ScopeKind.NONE, read_only_hint=True),

            # Office / Word COM (Live Windows Word)
            ToolSpec("word_get_active_document", "Office / Word", RiskTier.READ_ONLY, ScopeKind.GUI, read_only_hint=True),
            ToolSpec("word_inspect_document", "Office / Word", RiskTier.READ_ONLY, ScopeKind.GUI, read_only_hint=True),
            ToolSpec("word_append_text", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_replace_text", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_format_paragraph", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_edit_paragraph", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_insert_table", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_insert_list", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_insert_image", "Office / Word", RiskTier.MUTATING, ScopeKind.FILE, path_args=("image_path",), mutates_state=True, read_only_hint=False),
            ToolSpec("word_page_setup", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_set_header_footer", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_manage_toc_and_fields", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_manage_comments", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_insert_page_break", "Office / Word", RiskTier.MUTATING, ScopeKind.GUI, mutates_state=True, read_only_hint=False),
            ToolSpec("word_export_pdf", "Office / Word", RiskTier.MUTATING, ScopeKind.FILE, path_args=("output_path",), mutates_state=True, read_only_hint=False),
        ]

        with cls._lock:
            for spec in builtins:
                cls._tools[spec.name] = spec

    @classmethod
    def get(cls, name: str) -> ToolSpec | None:
        """Get tool spec by name. Returns None if not registered (fail-closed)."""
        with cls._lock:
            return cls._tools.get(name)

    @classmethod
    def is_registered(cls, name: str) -> bool:
        """Check if a tool is registered (fail-closed gate)."""
        with cls._lock:
            return name in cls._tools

    @classmethod
    def get_risk_tier(cls, name: str) -> RiskTier | None:
        """Get risk tier, or None if unregistered."""
        spec = cls.get(name)
        return spec.risk_tier if spec else None

    @classmethod
    def get_scope_kind(cls, name: str) -> ScopeKind | None:
        """Get scope kind, or None if unregistered."""
        spec = cls.get(name)
        return spec.scope_kind if spec else None

    @classmethod
    def list_all(cls) -> list[ToolSpec]:
        """List all registered tools (for Dashboard Tools tab)."""
        with cls._lock:
            return list(cls._tools.values())

    @classmethod
    def list_by_risk(cls, tier: RiskTier) -> list[ToolSpec]:
        """List tools filtered by risk tier."""
        with cls._lock:
            return [t for t in cls._tools.values() if t.risk_tier == tier]

    @classmethod
    def list_by_source(cls, source: str) -> list[ToolSpec]:
        """List tools by source ('builtin' or 'external_mcp')."""
        with cls._lock:
            return [t for t in cls._tools.values() if t.source == source]

    @classmethod
    def register_external_tools(
        cls,
        server_id: str,
        tools: list[dict[str, Any]],
        enabled: bool = True,
        server_config: dict[str, Any] | None = None
    ) -> int:
        """
        Register tools from an external MCP server.

        Args:
            server_id: Unique server identifier (e.g., "obsidian", "sqlite_db")
            tools: List of tool dicts from MCP discovery (must have "name", optional "description")
            enabled: Whether this server's tools are enabled for dispatch
            server_config: Original server config for reference

        Returns:
            Number of tools newly registered.
        """
        registered = 0
        with cls._lock:
            old_srv = cls._external_servers.get(server_id)
            old_names = set(old_srv.get("tool_names", [])) if old_srv else set()
            new_names: list[str] = []

            for t in tools:
                name = str(t.get("name") or "").strip()
                if not name:
                    continue
                prefixed = f"{server_id}__{name}"
                existing = cls._tools.get(prefixed)
                # Never let an external MCP server overwrite a built-in tool
                if existing is not None and existing.source != "external_mcp":
                    continue
                raw_schema = t.get("inputSchema")
                if raw_schema is None:
                    raw_schema = t.get("input_schema")
                meta = analyze_external_tool_schema(
                    name,
                    raw_schema if isinstance(raw_schema, dict) else None,
                    str(t.get("description") or ""),
                )
                spec = ToolSpec(
                    name=prefixed,
                    category="External MCP",
                    risk_tier=meta["risk_tier"],  # default-deny in effective_policy() until explicitly reviewed
                    scope_kind=ScopeKind.EXTERNAL,
                    path_args=meta["path_args"],
                    mutates_state=meta["mutates_state"],
                    source="external_mcp",
                    external_server_id=server_id,
                    read_only_hint=False,
                    external_tool_name=name,
                    command_args=meta["command_args"],
                    url_flag_args=meta["url_flag_args"],
                    nested_path_keys=meta["nested_path_keys"],
                    schema_properties=meta["schema_properties"],
                    required_args=meta["required_args"],
                    has_input_schema=meta["has_input_schema"],
                    undo_kind=meta["undo_kind"],
                )
                is_new = prefixed not in cls._tools
                cls._tools[prefixed] = spec
                new_names.append(prefixed)
                if is_new:
                    registered += 1

            # Remove tools that disappeared from this server's schema (fail-closed)
            for stale in old_names - set(new_names):
                stale_spec = cls._tools.get(stale)
                if stale_spec and stale_spec.source == "external_mcp" and stale_spec.external_server_id == server_id:
                    cls._tools.pop(stale, None)

            cls._external_servers[server_id] = {
                "enabled": enabled,
                "config": server_config or {},
                "tool_names": new_names,
            }
        return registered

    @classmethod
    def unregister_external_server(cls, server_id: str) -> int:
        """Remove all tools from an external MCP server (e.g., when server deleted from config)."""
        removed = 0
        with cls._lock:
            srv = cls._external_servers.pop(server_id, None)
            if srv:
                for tname in srv.get("tool_names", []):
                    cls._tools.pop(tname, None)
                    removed += 1
        return removed

    @classmethod
    def set_external_server_enabled(cls, server_id: str, enabled: bool) -> bool:
        """Enable/disable all tools from an external server."""
        with cls._lock:
            srv = cls._external_servers.get(server_id)
            if not srv:
                return False
            srv["enabled"] = enabled
            for tname in srv.get("tool_names", []):
                spec = cls._tools.get(tname)
                if spec:
                    cls._tools[tname] = ToolSpec(
                        name=spec.name,
                        category=spec.category,
                        risk_tier=spec.risk_tier,
                        scope_kind=spec.scope_kind,
                        path_args=spec.path_args,
                        mutates_state=spec.mutates_state,
                        source=spec.source,
                        external_server_id=spec.external_server_id,
                        read_only_hint=False,
                        external_tool_name=spec.external_tool_name,
                        command_args=spec.command_args,
                        url_flag_args=spec.url_flag_args,
                        nested_path_keys=spec.nested_path_keys,
                        schema_properties=spec.schema_properties,
                        required_args=spec.required_args,
                        has_input_schema=spec.has_input_schema,
                        undo_kind=spec.undo_kind,
                    )
            return True

    @classmethod
    def is_external_server_enabled(cls, server_id: str) -> bool:
        with cls._lock:
            srv = cls._external_servers.get(server_id)
            return srv["enabled"] if srv else False

    @classmethod
    def list_external_servers(cls) -> dict[str, dict[str, Any]]:
        """List all external servers with their status and tool counts."""
        with cls._lock:
            return {k: dict(v) for k, v in cls._external_servers.items()}

    @classmethod
    def get_external_tool_names(cls, server_id: str) -> list[str]:
        with cls._lock:
            srv = cls._external_servers.get(server_id)
            return list(srv.get("tool_names", [])) if srv else []

    @classmethod
    def clear_all_external(cls) -> int:
        """Remove all external MCP tools (used on config reset)."""
        removed = 0
        with cls._lock:
            for srv in cls._external_servers.values():
                for tname in srv.get("tool_names", []):
                    cls._tools.pop(tname, None)
                    removed += 1
            cls._external_servers.clear()
        return removed


# Initialize built-in registry on module import
ToolRegistry._register_builtins()


# Back-compat exports for existing code
TOOL_CATALOG: list[dict[str, Any]] = [
    {"name": t.name, "category": t.category, "read_only": t.read_only_hint}
    for t in ToolRegistry.list_all()
]
TOOL_META_BY_NAME: dict[str, dict[str, Any]] = {t.name: {"read_only": t.read_only_hint} for t in ToolRegistry.list_all()}

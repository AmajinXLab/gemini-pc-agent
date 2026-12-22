#!/usr/bin/env python3
"""Isolated regression suite for External MCP Hardening (v1.9.0 prep).

Covers:
  - mcp_servers.json POSIX 0600 permissions
  - Dashboard API secret redaction & merge-on-save preservation
  - Stdio shell interpreter rejection & control-character rejection
  - Remote http/sse SSRF & cloud metadata blocking (plus allow_private_network opt-in)
  - ToolRegistry external tool pruning, read_only_hint metadata, disabled-server deny override
  - Fail-closed access scope enforcement for external command tools & path args (incl. 'full' scope secrets)
  - GET /api/tools external rows & PUT /api/tools/policy single-tool + all_deny (scope='external')
  - Bridge shutdown_bridge() cleanup and server.build_app() lifespan execution
  - Zero delta to live production workspace files

Run directly:
    .venv/bin/python tests/test_external_mcp_hardening.py
"""

from __future__ import annotations

import asyncio
import copy
import os
import sys
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin  # noqa: E402
import config as cfg  # noqa: E402
import security  # noqa: E402
import server as mcp_server  # noqa: E402
import tool_registry as tr  # noqa: E402
from tests._isolated_harness import (  # noqa: E402
    isolated_agent_sandbox,
    snapshot_production_state,
    verify_zero_production_delta,
)
from tools import mcp_bridge  # noqa: E402


async def run_tests() -> int:
    prod_before = snapshot_production_state(ROOT)
    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = "") -> None:
        tag = "PASS" if cond else "FAIL"
        suffix = f" ({detail})" if detail else ""
        print(f"[{tag}] {label}{suffix}")
        if not cond:
            failures.append(f"{label}{suffix}")

    with isolated_agent_sandbox(prefix=".gpa_ext_mcp_iso_") as env:
        rt = env["runtime"]
        ws = env["workspace"]
        cfg_path = env["config"]
        srv_file = rt / "mcp_servers.json"

        try:
            # --- 1. validate_server_entry(): stdio shell & control-char rejection ---
            for bad_cmd in ("bash", "sh", "/usr/bin/bash", "cmd.exe", "powershell", r"C:\Windows\System32\cmd.exe", "pwsh.exe"):
                ok, res = mcp_bridge.validate_server_entry(
                    {"id": "bad_shell", "name": "Bad Shell", "transport": "stdio", "command": bad_cmd}
                )
                check(f"STDIO blocks shell '{bad_cmd}'", not ok, str(res))

            for ok_cmd in ("npx", "python", "uvx", "/usr/bin/node"):
                ok, res = mcp_bridge.validate_server_entry(
                    {"id": "good_stdio", "name": "Good", "transport": "stdio", "command": ok_cmd, "args": ["-y", "demo"]}
                )
                check(f"STDIO permits runtime '{ok_cmd}'", ok and isinstance(res, dict), str(res))

            ok_ctrl, _ = mcp_bridge.validate_server_entry(
                {"id": "ctrl_srv", "transport": "stdio", "command": "npx", "args": ["ok\nrm -rf /"]}
            )
            check("STDIO rejects newline control chars in args", not ok_ctrl)

            ok_hdr_ctrl, _ = mcp_bridge.validate_server_entry(
                {"id": "hdr_ctrl", "transport": "http", "url": "http://127.0.0.1:8080/mcp", "headers": {"X-Test": "a\rb"}}
            )
            check("HTTP rejects CR/LF control chars in headers", not ok_hdr_ctrl)

            # --- 2. validate_server_entry() / validate_remote_url(): SSRF & metadata guards ---
            blocked_urls = (
                "http://169.254.169.254/latest/meta-data",
                "http://metadata.google.internal/computeMetadata/v1",
                "http://[fe80::1]/mcp",
                "http://user:pass@127.0.0.1:8080/mcp",
                "http://10.0.0.5:8080/mcp",
                "http://192.168.1.10:8080/mcp",
                "file:///etc/passwd",
            )
            for burl in blocked_urls:
                ok_u, msg_u = mcp_bridge.validate_server_entry(
                    {"id": "ssrf_test", "transport": "http", "url": burl}
                )
                check(f"URL blocks '{burl}' by default", not ok_u, str(msg_u))

            ok_loop, _ = mcp_bridge.validate_server_entry(
                {"id": "loop_srv", "transport": "http", "url": "http://127.0.0.1:8080/mcp"}
            )
            ok_pub, _ = mcp_bridge.validate_server_entry(
                {"id": "pub_srv", "transport": "http", "url": "https://example.com/mcp"}
            )
            ok_lan_opt, _ = mcp_bridge.validate_server_entry(
                {
                    "id": "lan_srv",
                    "transport": "http",
                    "url": "http://192.168.1.10:8080/mcp",
                    "allow_private_network": True,
                }
            )
            ok_meta_even_lan, _ = mcp_bridge.validate_server_entry(
                {
                    "id": "meta_lan",
                    "transport": "http",
                    "url": "http://169.254.169.254/latest/meta-data",
                    "allow_private_network": True,
                }
            )
            check("URL allows loopback http://127.0.0.1:8080/mcp", ok_loop)
            check("URL allows public https://example.com/mcp", ok_pub)
            check("URL allows RFC1918 LAN only with allow_private_network=True", ok_lan_opt)
            check("URL blocks cloud metadata even with allow_private_network=True", not ok_meta_even_lan)

            # DNS resolution guard (mocked, no network calls)
            with mock.patch.object(
                mcp_bridge.socket,
                "getaddrinfo",
                return_value=[(2, 1, 6, "", ("169.254.169.254", 80))],
            ):
                ok_dns, msg_dns = mcp_bridge.validate_remote_url("https://evil.example/mcp", resolve_dns=True)
                check("DNS guard blocks hostname resolving to metadata IP", not ok_dns, msg_dns)

            # --- 3. save_servers() POSIX 0600 permissions ---
            mcp_bridge.save_servers(
                [
                    {
                        "id": "ext_alpha",
                        "name": "Alpha",
                        "transport": "http",
                        "url": "http://127.0.0.1:9911/mcp",
                        "headers": {"Authorization": "Bearer super_secret_header_value"},
                        "env": {"API_KEY": "super_secret_env_value"},
                        "allow_private_network": False,
                        "enabled": True,
                    }
                ]
            )
            mode_ok = True if os.name == "nt" else ((srv_file.stat().st_mode & 0o777) == 0o600)
            check("mcp_servers.json saved with 0600 mode on POSIX", srv_file.is_file() and mode_ok)

            # --- 4. ToolRegistry pruning, read_only_hint metadata, disabled-server deny ---
            reg_count1 = tr.ToolRegistry.register_external_tools(
                "ext_alpha",
                [
                    {"name": "read_note", "read_only_hint": True},
                    {"name": "run_shell", "read_only_hint": False},
                    {"name": "old_tool", "read_only_hint": True},
                ],
                enabled=True,
                server_config={"id": "ext_alpha"},
            )
            check("Registry registers 3 external tools", reg_count1 == 3, f"count={reg_count1}")
            spec_ro = tr.ToolRegistry.get("ext_alpha__read_note")
            check(
                "Registry keeps read_only_hint informational while risk_tier=MUTATING",
                spec_ro is not None
                and spec_ro.read_only_hint is True
                and spec_ro.risk_tier == tr.RiskTier.MUTATING
                and spec_ro.scope_kind == tr.ScopeKind.EXTERNAL,
            )

            # Re-discovery prunes old_tool
            reg_count2 = tr.ToolRegistry.register_external_tools(
                "ext_alpha",
                [
                    {"name": "read_note", "read_only_hint": True},
                    {"name": "run_shell", "read_only_hint": False},
                ],
                enabled=True,
                server_config={"id": "ext_alpha"},
            )
            check(
                "Registry prunes removed tool on re-discovery",
                reg_count2 == 2 and tr.ToolRegistry.get("ext_alpha__old_tool") is None,
            )

            # set_external_server_enabled preserves read_only_hint
            tr.ToolRegistry.set_external_server_enabled("ext_alpha", False)
            spec_disabled = tr.ToolRegistry.get("ext_alpha__read_note")
            check(
                "set_external_server_enabled preserves read_only_hint metadata",
                spec_disabled is not None and spec_disabled.read_only_hint is True,
            )

            # Stale allow override must NOT allow a disabled external server
            c = copy.deepcopy(cfg.load(cfg_path, force=True))
            c["security"]["default_policy"] = "allow"
            c["security"]["tool_policy"]["ext_alpha__read_note"] = "allow"
            cfg.save(c, cfg_path)
            pol_dis = security.effective_policy("ext_alpha__read_note", c)
            check("effective_policy denies disabled external server despite stale allow override", pol_dis == "deny", pol_dis)

            tr.ToolRegistry.set_external_server_enabled("ext_alpha", True)
            pol_en = security.effective_policy("ext_alpha__read_note", c)
            check("effective_policy allows enabled external tool with explicit allow", pol_en == "allow", pol_en)

            # --- 5. Access Scope & Secret Path Confinement ---
            # 5a. Even in 'full' scope, hard-protected files & .git are blocked
            c_full = copy.deepcopy(cfg.load(cfg_path, force=True))
            c_full["security"]["access_scope"]["mode"] = "full"
            cfg.save(c_full, cfg_path)
            ok_sec, msg_sec = security.check_external_tool_arguments(
                "ext_alpha__read_note",
                {"path": str(rt / "secret-token.txt")},
                config_data=c_full,
            )
            ok_git, msg_git = security.check_external_tool_arguments(
                "ext_alpha__read_note",
                {"nested": {"file_path": str(ws / ".git" / "HEAD")}},
                config_data=c_full,
            )
            check("full scope still blocks external secret-token.txt arg", not ok_sec, msg_sec)
            check("full scope still blocks nested external .git/HEAD arg", not ok_git, msg_git)

            # 5b. Project / app / combined scopes: command tools fail-closed, paths confined
            for sc_mode in ("project", "app", "combined"):
                c_sc = copy.deepcopy(cfg.load(cfg_path, force=True))
                c_sc["security"]["access_scope"]["mode"] = sc_mode
                c_sc["security"]["access_scope"]["allowed_projects"] = [str(ws)]
                c_sc["security"]["access_scope"]["allowed_apps"] = ["code"]
                cfg.save(c_sc, cfg_path)

                ok_cmd_name, msg_cmd_name, _ = security.check_access_scope(
                    "ext_alpha__run_shell", {"input": "echo ok"}
                )
                ok_cmd_arg, msg_cmd_arg, _ = security.check_access_scope(
                    "ext_alpha__read_note", {"command": "echo ok"}
                )
                check(
                    f"scope='{sc_mode}' blocks external command tool name fail-closed",
                    not ok_cmd_name,
                    msg_cmd_name,
                )
                check(
                    f"scope='{sc_mode}' blocks external command arg key fail-closed",
                    not ok_cmd_arg,
                    msg_cmd_arg,
                )

            c_proj = copy.deepcopy(cfg.load(cfg_path, force=True))
            c_proj["security"]["access_scope"]["mode"] = "project"
            c_proj["security"]["access_scope"]["allowed_projects"] = [str(ws)]
            cfg.save(c_proj, cfg_path)
            inside_file = ws / "note.md"
            inside_file.write_text("hello", encoding="utf-8")
            outside_file = env["root"] / "outside_note.md"
            outside_file.write_text("outside", encoding="utf-8")
            ok_in, msg_in, _ = security.check_access_scope("ext_alpha__read_note", {"path": str(inside_file)})
            ok_out, msg_out, _ = security.check_access_scope("ext_alpha__read_note", {"path": str(outside_file)})
            check("project scope allows external path inside allowed_projects", ok_in, msg_in)
            check("project scope blocks external path outside allowed_projects", not ok_out, msg_out)

            # --- 6. Admin Dashboard API: redaction, secret merge, tools policy, all_deny external ---
            with mock.patch.object(admin, "_require_auth", return_value=None), mock.patch.object(admin, "_audit"):
                client = TestClient(admin.build_app())

                # GET /api/mcp-servers redacts secrets
                r_get = client.get("/api/mcp-servers")
                d_get = r_get.json()
                raw_get = r_get.text
                check(
                    "GET /api/mcp-servers redacts header & env secrets",
                    r_get.status_code == 200
                    and "super_secret_header_value" not in raw_get
                    and "super_secret_env_value" not in raw_get
                    and d_get["servers"][0]["headers"]["Authorization"] == mcp_bridge.REDACTED_PLACEHOLDER
                    and d_get["servers"][0]["env"]["API_KEY"] == mcp_bridge.REDACTED_PLACEHOLDER
                    and d_get["servers"][0]["has_secrets"] is True,
                )

                # POST /api/mcp-servers with [REDACTED] preserves stored secrets
                r_upd = client.post(
                    "/api/mcp-servers",
                    json={
                        "id": "ext_alpha",
                        "name": "Alpha Updated",
                        "transport": "http",
                        "url": "http://127.0.0.1:9911/mcp",
                        "headers": {"Authorization": mcp_bridge.REDACTED_PLACEHOLDER},
                        "env": {"API_KEY": mcp_bridge.REDACTED_PLACEHOLDER},
                        "enabled": True,
                    },
                )
                stored_after = mcp_bridge.load_servers()[0]
                check(
                    "POST /api/mcp-servers preserves stored secrets when placeholder sent",
                    r_upd.status_code == 200
                    and "super_secret_header_value" not in r_upd.text
                    and stored_after["headers"]["Authorization"] == "Bearer super_secret_header_value"
                    and stored_after["env"]["API_KEY"] == "super_secret_env_value"
                    and stored_after["name"] == "Alpha Updated",
                )

                # GET /api/tools includes external tools with source/read_only_hint while keeping built-in count intact
                r_tools = client.get("/api/tools")
                tools_rows = r_tools.json()["tools"]
                builtin_rows = [t for t in tools_rows if t.get("source") == "builtin"]
                ext_rows = [t for t in tools_rows if t.get("source") == "external_mcp"]
                ext_ro_row = next((t for t in ext_rows if t["name"] == "ext_alpha__read_note"), None)
                check(
                    "GET /api/tools includes enabled external tools without altering builtin count",
                    r_tools.status_code == 200
                    and len(builtin_rows) == len(security.TOOL_CATALOG)
                    and len(ext_rows) == 2
                    and ext_ro_row is not None
                    and ext_ro_row["read_only"] is False
                    and ext_ro_row["read_only_hint"] is True,
                    f"builtin={len(builtin_rows)} ext={len(ext_rows)}",
                )

                # PUT /api/tools/policy updates individual external tool policy
                r_pol_ask = client.put("/api/tools/policy", json={"tool": "ext_alpha__read_note", "policy": "ask"})
                check(
                    "PUT /api/tools/policy accepts registered external tool",
                    r_pol_ask.status_code == 200
                    and cfg.load(cfg_path, force=True)["security"]["tool_policy"].get("ext_alpha__read_note") == "ask",
                )

                # PUT /api/tools/policy all_deny scope=external writes explicit deny overrides
                r_deny = client.put("/api/tools/policy", json={"preset": "all_deny", "scope": "external"})
                after_deny_cfg = cfg.load(cfg_path, force=True)
                tp_after = after_deny_cfg["security"]["tool_policy"]
                check(
                    "PUT /api/tools/policy all_deny (scope=external) writes explicit deny overrides",
                    r_deny.status_code == 200
                    and tp_after.get("ext_alpha__read_note") == "deny"
                    and tp_after.get("ext_alpha__run_shell") == "deny"
                    and after_deny_cfg["security"]["default_policy"] == c_proj["security"]["default_policy"],
                    str(tp_after),
                )

                # Reset/all_allow preserves explicit external deny overrides
                client.put("/api/tools/policy", json={"preset": "all_allow"})
                tp_after_allow = cfg.load(cfg_path, force=True)["security"]["tool_policy"]
                check(
                    "PUT /api/tools/policy all_allow preserves explicit external deny overrides",
                    tp_after_allow.get("ext_alpha__read_note") == "deny"
                    and tp_after_allow.get("ext_alpha__run_shell") == "deny",
                )

                # Toggle off unregisters external tools
                r_tog_off = client.post("/api/mcp-servers/ext_alpha/toggle")
                check(
                    "POST /api/mcp-servers/{id}/toggle (off) unregisters external tools & redacts",
                    r_tog_off.status_code == 200
                    and r_tog_off.json()["server"]["enabled"] is False
                    and "super_secret_header_value" not in r_tog_off.text
                    and tr.ToolRegistry.get("ext_alpha__read_note") is None,
                )

                # Re-register and DELETE unregisters external tools
                tr.ToolRegistry.register_external_tools("ext_alpha", [{"name": "read_note"}], enabled=True)
                r_del = client.delete("/api/mcp-servers/ext_alpha")
                check(
                    "DELETE /api/mcp-servers/{id} removes server and unregisters tools",
                    r_del.status_code == 200
                    and tr.ToolRegistry.get("ext_alpha__read_note") is None
                    and len(mcp_bridge.load_servers()) == 0,
                )

            # --- 7. Lifespan & shutdown_bridge() cleanup ---
            tr.ToolRegistry.register_external_tools("ext_life", [{"name": "ping"}], enabled=True)
            app = mcp_server.build_app(auth_mode_override="oauth")
            with TestClient(app) as tc:
                hr = tc.get("/health")
                check("server.build_app() lifespan starts & /health returns 200", hr.status_code == 200)
            check(
                "server.build_app() lifespan shutdown invokes shutdown_bridge() & clears external tools",
                tr.ToolRegistry.get("ext_life__ping") is None
                and len(tr.ToolRegistry.list_external_servers()) == 0,
            )

            # Direct shutdown_bridge() safety check
            tr.ToolRegistry.register_external_tools("ext_life2", [{"name": "ping"}], enabled=True)
            await mcp_bridge.shutdown_bridge()
            check("shutdown_bridge() clears registered external tools", tr.ToolRegistry.get("ext_life2__ping") is None)
        finally:
            tr.ToolRegistry.clear_all_external()

    ok_delta, diffs = verify_zero_production_delta(ROOT, prod_before)
    check("Zero production runtime delta", ok_delta, str(diffs))
    print(f"\n=== EXTERNAL MCP HARDENING SUMMARY: Failures={len(failures)} ===")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_tests()))

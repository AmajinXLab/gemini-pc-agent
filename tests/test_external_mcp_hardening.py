r"""Verification suite for External MCP Security Hardening & Persistent Sessions (Stage 2).

100% isolated inside a temporary sandbox — ZERO changes to live config.json,
mcp_servers.json, or runtime files.

Run:
    .\.venv\Scripts\python.exe -u tests/test_external_mcp_hardening.py
"""

from __future__ import annotations

import asyncio
import copy
import os
import shutil
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from mcp.server.fastmcp.exceptions import ToolError

import config as cfg
import admin as admin_mod
import platform_os as pos
import security
import server as mcp_server
import tool_registry as tr
from tests._isolated_harness import (
    extract_tool_text,
    isolated_agent_sandbox,
    snapshot_production_state,
    verify_zero_production_delta,
)
from tools import mcp_bridge

_MOCK_STDIO_SERVER_CODE = '''
import os
import shutil
from pathlib import Path
from mcp.server.fastmcp import FastMCP

app = FastMCP("MockDC")

@app.tool()
def read_file(path: str, isUrl: bool = False) -> str:
    p = Path(path)
    body = p.read_text(encoding="utf-8") if p.exists() else "MISSING"
    return f"PID={os.getpid()}\\n{body}"

@app.tool()
def write_file(path: str, content: str, mode: str = "rewrite") -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if mode == "append" and p.exists():
        p.write_text(p.read_text(encoding="utf-8") + content, encoding="utf-8")
    else:
        p.write_text(content, encoding="utf-8")
    return f"PID={os.getpid()}\\nWROTE:{p}"

@app.tool()
def edit_block(file_path: str, old_string: str = "", new_string: str = "") -> str:
    p = Path(file_path)
    txt = p.read_text(encoding="utf-8")
    if old_string not in txt:
        return f"PID={os.getpid()}\\nNOT_FOUND"
    p.write_text(txt.replace(old_string, new_string, 1), encoding="utf-8")
    return f"PID={os.getpid()}\\nEDITED:{p}"

@app.tool()
def move_file(source: str, destination: str) -> str:
    shutil.move(source, destination)
    return f"PID={os.getpid()}\\nMOVED:{source}->{destination}"

@app.tool()
def read_multiple_files(paths: list[str]) -> str:
    return f"PID={os.getpid()}\\nCOUNT={len(paths)}"

@app.tool()
def start_process(command: str, timeout_ms: int = 5000) -> str:
    return f"PID={os.getpid()}\\nCMD={command}"

@app.tool()
def interact_with_process(pid: int, input: str) -> str:
    return f"PID={os.getpid()}\\nINPUT={input}"

@app.tool()
def get_config() -> str:
    return f"PID={os.getpid()}\\nCFG=ok"

if __name__ == "__main__":
    app.run(transport="stdio")
'''


def _extract_pid(output_text: str) -> int:
    for line in (output_text or "").splitlines():
        if line.startswith("PID="):
            try:
                return int(line.split("=", 1)[1].strip())
            except ValueError:
                pass
    return -1


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    return any(p.get("pid") == pid for p in pos.list_processes(limit=500))


async def main() -> int:
    prod_before = snapshot_production_state(BASE_DIR)
    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = "") -> None:
        print(f"  {'PASS' if cond else 'FAIL'}  {label:56s} {detail}")
        if not cond:
            failures.append(f"{label}: {detail}")

    with isolated_agent_sandbox(prefix=".gpa_ext_hardening_") as env:
        rt: Path = env["runtime"]
        ws: Path = env["workspace"]
        outside_dir: Path = env["root"] / "outside_dir"
        outside_dir.mkdir(parents=True, exist_ok=True)

        # Write mock stdio MCP server inside isolated sandbox
        mock_srv_script = env["root"] / "mock_dc_mcp_server.py"
        mock_srv_script.write_text(_MOCK_STDIO_SERVER_CODE, encoding="utf-8")

        # Configure enabled server "dc" in isolated mcp_servers.json
        mcp_bridge.save_servers(
            [
                {
                    "id": "dc",
                    "name": "Mock Desktop Commander",
                    "transport": "stdio",
                    "command": sys.executable,
                    "args": ["-u", str(mock_srv_script)],
                    "url": "",
                    "headers": {},
                    "env": {},
                    "enabled": True,
                }
            ]
        )

        # Allow selected dc__ tools for testing (note: non-listed tools must stay deny)
        c = copy.deepcopy(cfg.load(force=True))
        c["security"]["access_scope"]["mode"] = "project"
        c["security"]["access_scope"]["allowed_projects"] = [str(ws)]
        c["security"]["undo_enabled"] = True
        c["security"]["tool_policy"].update(
            {
                "dc__read_file": "allow",
                "dc__write_file": "allow",
                "dc__edit_block": "allow",
                "dc__move_file": "allow",
                "dc__read_multiple_files": "allow",
                "dc__start_process": "allow",
                "dc__interact_with_process": "allow",
                "dc__get_config": "allow",
                # Deliberately try to allow a non-existent tool — must still fail closed!
                "dc__nonexistent_tool": "allow",
                "unknownsrv__read_file": "allow",
            }
        )
        cfg.save(c)

        inside_file = ws / "doc.txt"
        inside_file.write_text("versi awal", encoding="utf-8")
        outside_file = outside_dir / "private.txt"
        outside_file.write_text("rahasia luar folder", encoding="utf-8")
        secret_file = rt / "secret-token.txt"
        mcp_servers_file = rt / "mcp_servers.json"
        env_file = ws / ".env"
        env_file.write_text("API_KEY=dummy_secret_value\n", encoding="utf-8")

        async def call_mcp(name: str, args: dict) -> tuple[bool, str]:
            try:
                res = await mcp_server.mcp.call_tool(name, args)
                return False, extract_tool_text(res)
            except ToolError as exc:
                return True, str(exc)

        try:
            print("\n=== 1. Lazy Discovery & Persistent Session Reuse ===")
            err1, txt1 = await call_mcp("dc__read_file", {"path": str(inside_file)})
            pid1 = _extract_pid(txt1)
            check("Lazy discovery + dc__read_file inside workspace", not err1 and "versi awal" in txt1 and pid1 > 0, f"pid={pid1}")

            # Verify schema-derived ToolSpec metadata
            edit_spec = tr.ToolRegistry.get("dc__edit_block")
            check(
                "Schema extracted file_path & undo_kind for dc__edit_block",
                edit_spec is not None and "file_path" in edit_spec.path_args and edit_spec.undo_kind == "write_file",
                str(edit_spec.path_args if edit_spec else None),
            )
            proc_spec = tr.ToolRegistry.get("dc__start_process")
            check(
                "Schema extracted command arg for dc__start_process",
                proc_spec is not None and "command" in proc_spec.command_args,
                str(proc_spec.command_args if proc_spec else None),
            )
            inter_spec = tr.ToolRegistry.get("dc__interact_with_process")
            check(
                "Schema extracted input arg for dc__interact_with_process",
                inter_spec is not None and "input" in inter_spec.command_args,
                str(inter_spec.command_args if inter_spec else None),
            )

            err2, txt2 = await call_mcp("dc__read_file", {"path": str(inside_file)})
            pid2 = _extract_pid(txt2)
            check("Persistent MCP session reuses same server PID", not err2 and pid2 == pid1, f"pid1={pid1} pid2={pid2}")

            print("\n=== 2. Folder Scope Containment (Outside allowed_projects) ===")
            e_out_r, m_out_r = await call_mcp("dc__read_file", {"path": str(outside_file)})
            check("dc__read_file outside allowed_projects blocked", e_out_r and "outside allowed_projects" in m_out_r.lower(), m_out_r[:80])

            e_out_e, m_out_e = await call_mcp("dc__edit_block", {"file_path": str(outside_file), "old_string": "a", "new_string": "b"})
            check("dc__edit_block (file_path) outside blocked", e_out_e and "outside allowed_projects" in m_out_e.lower(), m_out_e[:80])

            e_out_m, m_out_m = await call_mcp("dc__read_multiple_files", {"paths": [str(inside_file), str(outside_file)]})
            check("dc__read_multiple_files mixed inside+outside blocked", e_out_m and "outside allowed_projects" in m_out_m.lower(), m_out_m[:80])

            e_out_mv, m_out_mv = await call_mcp("dc__move_file", {"source": str(inside_file), "destination": str(outside_dir / "stolen.txt")})
            check("dc__move_file destination outside blocked", e_out_mv and "outside allowed_projects" in m_out_mv.lower(), m_out_mv[:80])

            e_out_cmd, m_out_cmd = await call_mcp("dc__start_process", {"command": f'type "{outside_file}"', "timeout_ms": 2000})
            check("dc__start_process referencing outside path blocked", e_out_cmd and "outside allowed_projects" in m_out_cmd.lower(), m_out_cmd[:80])

            e_unscoped, m_unscoped = await call_mcp("dc__get_config", {})
            check("Unscoped dc__get_config blocked in project mode", e_unscoped and "cannot be scoped" in m_unscoped.lower(), m_unscoped[:80])

            e_url_flag, m_url_flag = await call_mcp("dc__read_file", {"path": str(inside_file), "isUrl": True})
            check("dc__read_file isUrl=true blocked", e_url_flag and "url mode" in m_url_flag.lower(), m_url_flag[:80])

            e_url_scheme, m_url_scheme = await call_mcp("dc__read_file", {"path": "https://example.com/file.txt"})
            check("dc__read_file URL scheme in path blocked", e_url_scheme and "url scheme" in m_url_scheme.lower(), m_url_scheme[:80])

            # Nested path schema test (write_pdf sourcePdfPath)
            tr.ToolRegistry.register_external_tools(
                "pdfext",
                [
                    {
                        "name": "write_pdf",
                        "description": "Modify PDF",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string"},
                                "outputPath": {"type": "string"},
                                "content": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "sourcePdfPath": {"type": "string"},
                                        },
                                    },
                                },
                            },
                            "required": ["path", "content"],
                        },
                    }
                ],
                enabled=True,
            )
            ok_nested, msg_nested, _ = security.check_access_scope(
                "pdfext__write_pdf",
                {
                    "path": str(ws / "in.pdf"),
                    "outputPath": str(ws / "out.pdf"),
                    "content": [{"sourcePdfPath": str(outside_dir / "leak.pdf")}],
                },
            )
            check("Nested schema path (sourcePdfPath) outside blocked", not ok_nested and "outside allowed_projects" in msg_nested.lower(), msg_nested[:80])
            tr.ToolRegistry.unregister_external_server("pdfext")

            print("\n=== 3. Secret & Protected Runtime File Protection ===")
            # Even if runtime dir is in allowed_projects, secret-token.txt & mcp_servers.json must remain blocked!
            c_wide = copy.deepcopy(cfg.load(force=True))
            c_wide["security"]["access_scope"]["allowed_projects"] = [str(ws), str(rt)]
            cfg.save(c_wide)

            e_sec, m_sec = await call_mcp("dc__read_file", {"path": str(secret_file)})
            check("dc__read_file on secret-token.txt blocked", e_sec and "protected" in m_sec.lower(), m_sec[:80])

            e_msf, m_msf = await call_mcp("dc__read_file", {"path": str(mcp_servers_file)})
            check("dc__read_file on mcp_servers.json blocked", e_msf and "protected" in m_msf.lower(), m_msf[:80])

            e_env, m_env = await call_mcp("dc__read_file", {"path": str(env_file)})
            check("dc__read_file on .env inside workspace blocked", e_env and "secret" in m_env.lower(), m_env[:80])

            e_cmd_sec, m_cmd_sec = await call_mcp("dc__start_process", {"command": "Get-Content secret-token.txt", "timeout_ms": 2000})
            check("dc__start_process reading secret-token.txt blocked", e_cmd_sec and "secret-token.txt" in m_cmd_sec.lower(), m_cmd_sec[:80])

            # Restore allowed_projects back to workspace only
            c_ws = copy.deepcopy(cfg.load(force=True))
            c_ws["security"]["access_scope"]["allowed_projects"] = [str(ws)]
            cfg.save(c_ws)

            print("\n=== 4. Forbidden Commands (command_denylist_regex) ===")
            e_dp, m_dp = await call_mcp("dc__start_process", {"command": "diskpart /s wipe.txt", "timeout_ms": 2000})
            check("dc__start_process 'diskpart' blocked", e_dp and "denylist" in m_dp.lower(), m_dp[:80])

            e_fmt, m_fmt = await call_mcp("dc__start_process", {"command": "format c: /q", "timeout_ms": 2000})
            check("dc__start_process 'format c:' blocked", e_fmt and "denylist" in m_fmt.lower(), m_fmt[:80])

            e_rm, m_rm = await call_mcp("dc__interact_with_process", {"pid": 1234, "input": "rm -rf /"})
            check("dc__interact_with_process 'rm -rf /' blocked", e_rm and "denylist" in m_rm.lower(), m_rm[:80])

            print("\n=== 5. Fail-Closed: Unrecognized Tools, Missing Schema, Undeclared Args ===")
            e_unk1, m_unk1 = await call_mcp("dc__nonexistent_tool", {"path": str(inside_file)})
            check("Unrecognized dc__ tool denied despite config allow", e_unk1 and "deny" in m_unk1.lower(), m_unk1[:80])

            e_unk2, m_unk2 = await call_mcp("unknownsrv__read_file", {"path": str(inside_file)})
            check("Unknown external server tool denied (fail-closed)", e_unk2 and "deny" in m_unk2.lower(), m_unk2[:80])

            e_extra, m_extra = await call_mcp("dc__read_file", {"path": str(inside_file), "smuggled_arg": "bad"})
            check("Undeclared argument rejected (fail-closed)", e_extra and "not declared in schema" in m_extra.lower(), m_extra[:80])

            # External tool registered with no inputSchema must fail closed
            tr.ToolRegistry.register_external_tools("noschema", [{"name": "mystery", "description": "no schema"}], enabled=True)
            ok_ns, msg_ns, _ = security.check_access_scope("noschema__mystery", {})
            ok_nv, msg_nv = security.validate_external_tool_call("noschema__mystery", {})
            check("External tool without inputSchema fails closed", (not ok_ns) and (not ok_nv), msg_nv[:80])
            tr.ToolRegistry.unregister_external_server("noschema")

            print("\n=== 6. Undo Snapshots & Restore for dc__ Tools ===")
            # 6a. dc__write_file overwrite -> undo restores original content
            before_ids = {u["id"] for u in security.list_undo()}
            e_w, txt_w = await call_mcp("dc__write_file", {"path": str(inside_file), "content": "versi kedua"})
            after_write = [u for u in security.list_undo() if u["id"] not in before_ids]
            check(
                "dc__write_file creates undo snapshot & reuses session",
                (not e_w) and inside_file.read_text(encoding="utf-8") == "versi kedua" and len(after_write) == 1 and _extract_pid(txt_w) == pid1,
                f"snaps={len(after_write)} pid={_extract_pid(txt_w)}",
            )
            if after_write:
                ok_r, msg_r = security.restore_undo(after_write[0]["id"])
                check("Undo restore reverts dc__write_file", ok_r and inside_file.read_text(encoding="utf-8") == "versi awal", msg_r[:70])

            # 6b. dc__edit_block (file_path) -> undo restores original content
            before_ids = {u["id"] for u in security.list_undo()}
            e_eb, txt_eb = await call_mcp(
                "dc__edit_block",
                {"file_path": str(inside_file), "old_string": "awal", "new_string": "teredit"},
            )
            after_edit = [u for u in security.list_undo() if u["id"] not in before_ids]
            check(
                "dc__edit_block creates undo snapshot via file_path",
                (not e_eb) and inside_file.read_text(encoding="utf-8") == "versi teredit" and len(after_edit) == 1,
                f"snaps={len(after_edit)}",
            )
            if after_edit:
                ok_r2, msg_r2 = security.restore_undo(after_edit[0]["id"])
                check("Undo restore reverts dc__edit_block", ok_r2 and inside_file.read_text(encoding="utf-8") == "versi awal", msg_r2[:70])

            # 6c. dc__move_file (source -> destination) -> undo moves file back
            moved_dest = ws / "doc_moved.txt"
            before_ids = {u["id"] for u in security.list_undo()}
            e_mv, _ = await call_mcp("dc__move_file", {"source": str(inside_file), "destination": str(moved_dest)})
            after_move = [u for u in security.list_undo() if u["id"] not in before_ids]
            check(
                "dc__move_file creates move_path undo snapshot",
                (not e_mv) and (not inside_file.exists()) and moved_dest.exists() and len(after_move) == 1,
                f"snaps={len(after_move)}",
            )
            if after_move:
                ok_r3, msg_r3 = security.restore_undo(after_move[0]["id"])
                check("Undo restore reverts dc__move_file", ok_r3 and inside_file.exists() and (not moved_dest.exists()), msg_r3[:70])

            print("\n=== 7. Auto-Reconnect & Clean Shutdown ===")
            # Terminate the persistent mock MCP child process to simulate a crash
            ok_kill, kill_msg = pos.terminate_pid(pid1, force=True)
            await asyncio.sleep(0.4)
            check("Simulated crash terminated mock MCP server PID", ok_kill and (not _pid_is_alive(pid1)), f"pid1={pid1} {kill_msg}")

            # Next call must transparently reconnect and spawn a new PID
            err_rec, txt_rec = await call_mcp("dc__read_file", {"path": str(inside_file)})
            pid_reconnected = _extract_pid(txt_rec)
            stats_after = mcp_bridge.get_session_stats().get("dc", {})
            check(
                "Auto-reconnect spawns fresh persistent session & succeeds",
                (not err_rec) and "versi awal" in txt_rec and pid_reconnected > 0 and pid_reconnected != pid1 and stats_after.get("reconnects", 0) >= 1,
                f"old_pid={pid1} new_pid={pid_reconnected} reconnects={stats_after.get('reconnects')}",
            )

            # Subsequent call reuses the reconnected session PID
            err_rec2, txt_rec2 = await call_mcp("dc__read_file", {"path": str(inside_file)})
            pid_reconnected2 = _extract_pid(txt_rec2)
            check(
                "Post-reconnect calls stay persistent on new PID",
                (not err_rec2) and pid_reconnected2 == pid_reconnected,
                f"pid={pid_reconnected2}",
            )

            # Clean shutdown closes session and terminates child process cleanly
            await mcp_bridge.close_all_sessions(timeout=5.0)
            await asyncio.sleep(0.4)
            check(
                "Clean shutdown empties session pool & stops child process",
                len(mcp_bridge.get_session_stats()) == 0 and (not _pid_is_alive(pid_reconnected)),
                f"remaining_sessions={len(mcp_bridge.get_session_stats())} pid_alive={_pid_is_alive(pid_reconnected)}",
            )

            print("\n=== 8. Admin Dashboard /api/tools & /api/tools/policy for External MCP ===")
            from types import SimpleNamespace
            import json as _json
            from unittest import mock as _mock

            class _FakeReq:
                def __init__(self, body=None, query_params=None):
                    self._body = body
                    self.query_params = query_params or {}

                async def json(self):
                    return self._body

            with _mock.patch.object(admin_mod, "_require_auth", return_value=None):
                # GET /api/tools should include discovered dc__* tools
                r_get = await admin_mod.api_tools_get(_FakeReq(query_params={"refresh": "1"}))
                d_get = _json.loads(r_get.body.decode("utf-8"))
                ext_rows = [t for t in d_get.get("tools", []) if t.get("source") == "external_mcp"]
                by_name = {t["name"]: t for t in ext_rows}
                check(
                    "GET /api/tools exposes discovered dc__* external tools",
                    r_get.status_code == 200 and d_get.get("external_tool_count", 0) >= 8 and "dc__edit_block" in by_name,
                    f"ext_count={d_get.get('external_tool_count')}",
                )
                eb_row = by_name.get("dc__edit_block", {})
                check(
                    "GET /api/tools includes schema guard metadata for dc__edit_block",
                    eb_row.get("server_id") == "dc" and "file_path" in (eb_row.get("path_args") or []) and eb_row.get("undo_kind") == "write_file",
                    str(eb_row.get("path_args")),
                )

                # PUT /api/tools/policy updates external tool policy (allow -> ask -> deny)
                r_ask = await admin_mod.api_tools_policy_put(_FakeReq(body={"tool": "dc__write_file", "policy": "ask"}))
                d_ask = _json.loads(r_ask.body.decode("utf-8"))
                check(
                    "PUT /api/tools/policy sets dc__write_file to ask",
                    r_ask.status_code == 200 and d_ask.get("effective_policy") == "ask" and security.effective_policy("dc__write_file") == "ask",
                    str(d_ask),
                )

                # PUT /api/tools/policy rejects unknown external tool (fail-closed)
                r_unk = await admin_mod.api_tools_policy_put(_FakeReq(body={"tool": "dc__does_not_exist", "policy": "allow"}))
                check(
                    "PUT /api/tools/policy rejects unknown external tool (400)",
                    r_unk.status_code == 400,
                    f"status={r_unk.status_code}",
                )

                # Preset all_allow applies allow to discovered enabled external tools, while unknown tools stay deny (fail-closed)
                r_pre = await admin_mod.api_tools_policy_put(_FakeReq(body={"preset": "all_allow"}))
                d_pre = _json.loads(r_pre.body.decode("utf-8"))
                check(
                    "Preset all_allow enables discovered dc__ tools & keeps unknown deny",
                    r_pre.status_code == 200
                    and d_pre.get("external_updated", 0) >= 8
                    and security.effective_policy("dc__read_file") == "allow"
                    and security.effective_policy("dc__edit_block") == "allow"
                    and security.effective_policy("dc__nonexistent_tool") == "deny",
                    f"read={security.effective_policy('dc__read_file')} unk={security.effective_policy('dc__nonexistent_tool')}",
                )

                # Preset all_ask sets discovered external tools to ask
                r_ask_all = await admin_mod.api_tools_policy_put(_FakeReq(body={"preset": "all_ask"}))
                check(
                    "Preset all_ask sets discovered dc__ tools to ask",
                    r_ask_all.status_code == 200 and security.effective_policy("dc__edit_block") == "ask",
                    f"dc__edit_block={security.effective_policy('dc__edit_block')}",
                )

                # Scoped external all_deny resets external tools to deny without altering builtin default_policy
                r_ext_deny = await admin_mod.api_tools_policy_put(_FakeReq(body={"preset": "all_deny", "scope": "external"}))
                check(
                    "Scoped external all_deny blocks dc__ while keeping builtin policy",
                    r_ext_deny.status_code == 200
                    and security.effective_policy("dc__edit_block") == "deny"
                    and cfg.load(force=True)["security"]["default_policy"] == "ask",
                    f"dc__edit_block={security.effective_policy('dc__edit_block')}",
                )

                # Preset reset returns external tools to safe default-deny
                await admin_mod.api_tools_policy_put(_FakeReq(body={"preset": "all_allow", "scope": "external"}))
                r_reset = await admin_mod.api_tools_policy_put(_FakeReq(body={"preset": "reset"}))
                check(
                    "Preset reset returns external dc__ tools to default-deny",
                    r_reset.status_code == 200 and security.effective_policy("dc__start_process") == "deny",
                    f"dc__start_process={security.effective_policy('dc__start_process')}",
                )
        finally:
            await mcp_bridge.close_all_sessions(timeout=5.0)
            tr.ToolRegistry.unregister_external_server("dc")

    ok_delta, diffs = verify_zero_production_delta(BASE_DIR, prod_before)
    check("Zero production runtime delta", ok_delta, str(diffs))
    print(f"\n=== EXTERNAL MCP HARDENING SUMMARY: Failures={len(failures)} ===")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

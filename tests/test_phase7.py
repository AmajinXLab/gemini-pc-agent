r"""Phase 7 verification suite (Tahap 7A/7B/7C):
- Version + Update API + Multi-Profile Presets
- Agentic Brain (`AGENT_RULES.md`, 4 presets, dynamic instructions, `pc://agent/rules`, `agent_bootstrap`)
- Native Obsidian Vault tools (`obsidian_list`, `obsidian_search`, `obsidian_read`, `obsidian_write`)
  plus strict vault confinement and security guardrails
- Live MCP server tool count == 58 and live Admin API endpoints

Run after restarting server & admin:
  .\.venv\Scripts\python.exe tests/test_phase7.py
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agent_brain
import config as cfg
import profiles as profiles_mod
import security
import server as mcp_server

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

FAILS = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global FAILS
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" ({detail})" if detail else ""))
    if not cond:
        FAILS += 1


def _admin_login_session(base_url: str, admin_token: str) -> tuple[urllib.request.OpenerDirector, str]:
    import http.cookiejar

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(
        f"{base_url}/api/login",
        data=json.dumps({"token": admin_token}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return opener, str(data.get("csrf_token", ""))


def _api_json(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    path: str,
    method: str = "GET",
    csrf: str = "",
    body: dict | None = None,
) -> tuple[int, dict]:
    headers = {}
    data = None
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    with opener.open(req, timeout=8) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


async def check_live_mcp() -> None:
    token = (ROOT / "secret-token.txt").read_text(encoding="utf-8").strip()
    url = f"http://127.0.0.1:{int(cfg.get('server.port', 8767))}/mcp?token={token}"
    async with streamablehttp_client(url, timeout=15) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            names = {t.name for t in tools}
            check("Live MCP tool count >= 58", len(tools) >= 58, f"count={len(tools)}")
            for obs in ("obsidian_list", "obsidian_search", "obsidian_read", "obsidian_write"):
                check(f"MCP exposes {obs}", obs in names)

            resources = (await session.list_resources()).resources
            r_uris = {str(r.uri) for r in resources}
            check("MCP exposes pc://agent/rules resource", "pc://agent/rules" in r_uris, f"uris={sorted(r_uris)}")

            rules_res = await session.read_resource("pc://agent/rules")
            rules_text = rules_res.contents[0].text if rules_res.contents else ""
            check("pc://agent/rules readable", "Active Persona" in rules_text, f"len={len(rules_text)}")

            prompts = (await session.list_prompts()).prompts
            p_names = {p.name for p in prompts}
            check("MCP exposes agent_bootstrap prompt", "agent_bootstrap" in p_names)

            boot = await session.get_prompt("agent_bootstrap", arguments={"task": "Inspect repository"})
            boot_text = boot.messages[0].content.text if boot.messages else ""
            check("agent_bootstrap prompt renders rules + task", "Inspect repository" in boot_text)

            # Live obsidian_list & obsidian_write/read through MCP tool execution
            res_list = await session.call_tool("obsidian_list", {})
            txt_list = res_list.content[0].text if res_list.content else ""
            check("Live MCP obsidian_list succeeds", "alpha.md" in txt_list, txt_list[:80])

            res_deny = await session.call_tool("obsidian_read", {"note_path": "../secret-token.txt"})
            txt_deny = res_deny.content[0].text if res_deny.content else ""
            check("Live MCP blocks .. traversal", "ERROR" in txt_deny, txt_deny[:80])


def main() -> int:
    cfg_path = ROOT / "config.json"
    rules_path = ROOT / "AGENT_RULES.md"
    test_vault = ROOT / "logs" / "_test_vault"

    orig_cfg_text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else None
    orig_rules_text = rules_path.read_text(encoding="utf-8") if rules_path.exists() else None

    try:
        # 1. Version & Profile sanity
        ver = cfg.get_app_version()
        check("App VERSION non-empty", bool(ver and ver[0].isdigit()), f"version={ver}")
        check("install.ps1 & install.sh exist", (ROOT / "install.ps1").is_file() and (ROOT / "install.sh").is_file())
        builtin_ids = {p["id"] for p in profiles_mod.list_profiles()["profiles"]}
        check("Built-in security profiles present", {"safe_coding", "read_only", "full_control"}.issubset(builtin_ids))

        profiles_mod.apply_profile("safe_coding")
        synced_rules = agent_brain.load_rules()
        check(
            "apply_profile('safe_coding') syncs AGENT_RULES.md",
            synced_rules["persona"] == "coding" and "Senior Software Engineer" in synced_rules["content"],
        )

        # 2. Agentic Brain unit checks
        presets = {p["id"] for p in agent_brain.list_presets()}
        check("Agent Brain has 4 persona presets", presets == {"coding", "assistant", "obsidian", "custom"})

        res_obs = agent_brain.apply_persona_preset("obsidian")
        check("Apply obsidian persona", res_obs["persona"] == "obsidian" and "obsidian_list" in res_obs["content"])

        res_cust = agent_brain.save_rules("# Custom Agent Rule\nVerify twice before edits.\n", persona="custom")
        check("Save custom AGENT_RULES.md", res_cust["persona"] == "custom" and "Verify twice" in res_cust["content"])
        instr = agent_brain.build_mcp_instructions()
        check("build_mcp_instructions includes AGENT_RULES.md", "Verify twice before edits." in instr)

        # 3. Obsidian Vault unit + guardrail checks
        if test_vault.exists():
            shutil.rmtree(test_vault)
        test_vault.mkdir(parents=True, exist_ok=True)
        cfg.set_value("features.obsidian_vault_dir", str(test_vault))
        cfg.load(force=True)

        # Retrieve registered tool callables directly from server.mcp
        tm = {t.name: t.fn for t in mcp_server.mcp._tool_manager.list_tools()}
        check("obsidian_* tools registered in ToolManager", all(k in tm for k in ("obsidian_list", "obsidian_search", "obsidian_read", "obsidian_write")))

        w1 = tm["obsidian_write"]("Projects/alpha", "# Alpha\nInitial line.", mode="create")
        check("obsidian_write create appends .md", w1.startswith("OK:") and (test_vault / "Projects" / "alpha.md").is_file(), w1)

        w2 = tm["obsidian_write"]("Projects/alpha.md", "Duplicate", mode="create")
        check("obsidian_write mode=create rejects existing", w2.startswith("ERROR:"), w2)

        w3 = tm["obsidian_write"]("Projects/alpha.md", "## Second Section\nAdded note content.", mode="append")
        check("obsidian_write mode=append succeeds", w3.startswith("OK:"), w3)

        r1 = tm["obsidian_read"]("Projects/alpha")
        check("obsidian_read resolves without .md", "# Projects/alpha.md" in r1 and "Added note content." in r1)

        s1 = tm["obsidian_search"]("Added note")
        check("obsidian_search finds content", "Projects/alpha.md:" in s1, s1)

        l1 = tm["obsidian_list"]()
        check("obsidian_list lists note", "Projects/alpha.md" in l1, l1)

        # Path traversal & protected path guardrails
        for bad_name, bad_arg in [
            ("dotdot", "../secret-token.txt"),
            ("abs_unix", "/etc/passwd.md"),
            ("drive_win", "C:\\Windows\\win.ini"),
            ("protected_obsidian", ".obsidian/workspace.md"),
            ("protected_git", ".git/config.md"),
            ("non_markdown", "payload.ps1"),
        ]:
            out = tm["obsidian_write"](bad_arg, "blocked")
            check(f"obsidian_write blocks {bad_name}", out.startswith("ERROR:"), out)

        # Optional symlink escape check (only if OS grants symlink creation without elevation)
        outside = ROOT / "logs" / "_outside_escape.md"
        outside.write_text("secret outside", encoding="utf-8")
        sym = test_vault / "escape_link.md"
        try:
            os.symlink(outside, sym)
            esc_read = tm["obsidian_read"]("escape_link.md")
            check("obsidian_read blocks symlink escape", esc_read.startswith("ERROR:"), esc_read)
        except OSError:
            print("[SKIP] Symlink creation unavailable on non-elevated Windows; verifying _is_within guard directly")
            check("security._is_within rejects outside path", not security._is_within(outside, test_vault))
        finally:
            if sym.is_symlink() or sym.exists():
                try:
                    sym.unlink()
                except OSError:
                    pass
            if outside.exists():
                outside.unlink()

        # Restore preset to coding cleanly before checking live endpoints
        agent_brain.apply_persona_preset("coding")

        # 4. Live MCP server checks (pointing live vault temporarily via hot-reload config)
        asyncio.run(check_live_mcp())

        # 5. Live Admin HTTP API checks
        admin_port = int(cfg.get("admin.port", 8768))
        admin_url = f"http://127.0.0.1:{admin_port}"
        admin_tok = (ROOT / "admin-token.txt").read_text(encoding="utf-8").strip()
        with urllib.request.urlopen(f"{admin_url}/health", timeout=5) as hr:
            hdata = json.loads(hr.read().decode("utf-8"))
            check("Admin /health reports version", hdata.get("status") == "ok" and hdata.get("version") == ver, str(hdata))

        opener, csrf = _admin_login_session(admin_url, admin_tok)
        st_get, rules_api = _api_json(opener, admin_url, "/api/agent-rules")
        check("GET /api/agent-rules returns 200", st_get == 200 and "content" in rules_api)

        st_pre, pre_api = _api_json(
            opener, admin_url, "/api/agent-rules/preset", method="POST", csrf=csrf, body={"persona": "assistant"}
        )
        check("POST /api/agent-rules/preset works", st_pre == 200 and pre_api.get("persona") == "assistant")

        st_put, put_api = _api_json(
            opener,
            admin_url,
            "/api/agent-rules",
            method="PUT",
            csrf=csrf,
            body={"content": "# Restored\nKeep clean.\n", "persona": "custom"},
        )
        check("PUT /api/agent-rules works", st_put == 200 and "Restored" in put_api.get("content", ""))

        print(f"\nPhase 7 checks finished: FAILS={FAILS}")
        return 1 if FAILS else 0

    finally:
        if test_vault.exists():
            shutil.rmtree(test_vault, ignore_errors=True)
        if orig_cfg_text is not None:
            cfg_path.write_text(orig_cfg_text, encoding="utf-8")
            cfg.load(force=True)
        if orig_rules_text is not None:
            rules_path.write_text(orig_rules_text, encoding="utf-8")
        elif rules_path.exists():
            rules_path.unlink()


if __name__ == "__main__":
    raise SystemExit(main())

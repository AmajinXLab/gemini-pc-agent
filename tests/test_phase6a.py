"""End-to-end verification suite for Stage 6A: Autostart toggle (F-601) & Access Scope (F-602)."""

from __future__ import annotations

import asyncio
import copy
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config as cfg

ADMIN_BASE = "http://127.0.0.1:8768"
MCP_BASE = "http://127.0.0.1:8767"


class AdminClient:
    def __init__(self, token: str):
        self.token = token
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.csrf = ""

    def req(self, method: str, path: str, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if method != "GET" and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        r = urllib.request.Request(ADMIN_BASE + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(r, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def login(self):
        c, d = self.req("POST", "/api/login", {"token": self.token})
        assert c == 200, f"admin login failed: {c}"
        self.csrf = d["csrf_token"]


async def main() -> int:
    mcp_token = (BASE_DIR / "secret-token.txt").read_text(encoding="utf-8-sig").strip()
    admin_token = (BASE_DIR / "admin-token.txt").read_text(encoding="utf-8-sig").strip()
    admin = AdminClient(admin_token)
    admin.login()

    orig_cfg = copy.deepcopy(cfg.load(force=True))
    _, orig_auto = admin.req("GET", "/api/autostart")
    orig_auto_enabled = bool(orig_auto.get("enabled", False))
    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = ""):
        print(f"  {'PASS' if cond else 'FAIL'}  {label:42s} {detail}")
        if not cond:
            failures.append(f"{label}: {detail}")

    proj_dir = BASE_DIR / "logs"
    test_in_proj = proj_dir / "_scope_test.txt"

    try:
        # 1. F-601 Autostart toggle ON -> OFF -> restore original (must NOT kill MCP server!)
        c_on, d_on = admin.req("POST", "/api/autostart", {"enabled": True})
        c_off, d_off = admin.req("POST", "/api/autostart", {"enabled": False})
        check(
            "F-601 autostart toggle ON & OFF",
            c_on == 200 and d_on.get("enabled") is True and c_off == 200 and d_off.get("enabled") is False,
            f"on={d_on.get('enabled')} off={d_off.get('enabled')}",
        )

        # 2. F-602 helper: detect open apps
        c_apps, d_apps = admin.req("GET", "/api/apps/open")
        check("F-602 /api/apps/open detects windows", c_apps == 200 and isinstance(d_apps.get("apps"), list), f"found={len(d_apps.get('apps', []))}")

        async with streamablehttp_client(f"{MCP_BASE}/{mcp_token}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call(name: str, args: dict):
                    res = await session.call_tool(name, args)
                    txt = " | ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                    return res.isError, txt

                def set_scope(mode: str, projects=None, apps=None, restrict_gui=True):
                    c = copy.deepcopy(orig_cfg)
                    c["security"]["access_scope"] = {
                        "mode": mode,
                        "allowed_projects": projects or [],
                        "allowed_apps": apps or [],
                        "restrict_global_gui": restrict_gui,
                    }
                    rc, _ = admin.req("PUT", "/api/config", c)
                    assert rc == 200

                # 3. Fail-closed when mode=project with empty allowed_projects
                set_scope("project", projects=[])
                err, txt = await call("read_file", {"path": str(BASE_DIR / "README.md")})
                check("F-602 project fail-closed when empty", err and "no allowed_projects" in txt.lower(), txt[:70])

                # 4. Mode=project: inside allowed_projects works, outside & escapes blocked
                set_scope("project", projects=[str(proj_dir)])
                err_ok, txt_ok = await call("write_file", {"path": str(test_in_proj), "content": "inside-project"})
                check("F-602 project allows write inside", (not err_ok) and test_in_proj.exists(), txt_ok[:60])

                err_out, txt_out = await call("read_file", {"path": str(BASE_DIR / "server.py")})
                check("F-602 project blocks file outside", err_out and "outside allowed_projects" in txt_out.lower(), txt_out[:70])

                err_cmd_ok, txt_cmd_ok = await call("run_command", {"command": "Write-Output 'IN_PROJ'"})
                check("F-602 project allows safe cmd in cwd", (not err_cmd_ok) and "IN_PROJ" in txt_cmd_ok, "ok")

                err_cmd_esc, txt_cmd_esc = await call("run_command", {"command": "Get-Content C:\\Windows\\win.ini"})
                check("F-602 project blocks cmd path escape", err_cmd_esc and "outside allowed_projects" in txt_cmd_esc.lower(), txt_cmd_esc[:70])

                err_cmd_dot, txt_cmd_dot = await call("run_command", {"command": "cd ..; ls"})
                check("F-602 project blocks cmd '..' escape", err_cmd_dot and "traversal" in txt_cmd_dot.lower(), txt_cmd_dot[:70])

                err_gui, txt_gui = await call("open_application", {"target": "notepad.exe"})
                check("F-602 project blocks open_application", err_gui, txt_gui[:70])

                # 5. Mode=app: blocks files/shell & disallowed apps, allows listed app
                set_scope("app", apps=["notepad"])
                err_f, txt_f = await call("read_file", {"path": str(test_in_proj)})
                check("F-602 app mode blocks read_file", err_f and "app" in txt_f.lower(), txt_f[:70])

                err_sh, txt_sh = await call("run_command", {"command": "echo hi"})
                check("F-602 app mode blocks run_command", err_sh and "app" in txt_sh.lower(), txt_sh[:70])

                err_bad_app, txt_bad_app = await call("open_application", {"target": "calc.exe"})
                check("F-602 app mode blocks unlisted app", err_bad_app and "not in allowed_apps" in txt_bad_app.lower(), txt_bad_app[:70])

                err_bad_win, txt_bad_win = await call("focus_window", {"title_filter": "Chrome"})
                check("F-602 app mode blocks unlisted window", err_bad_win and "not in allowed_apps" in txt_bad_win.lower(), txt_bad_win[:70])

                # 6. Mode=combined: allows project file AND blocks unlisted app
                set_scope("combined", projects=[str(proj_dir)], apps=["notepad"])
                err_c_ok, txt_c_ok = await call("read_file", {"path": str(test_in_proj)})
                err_c_no, txt_c_no = await call("open_application", {"target": "calc.exe"})
                check("F-602 combined mode enforces both", (not err_c_ok) and "inside-project" in txt_c_ok and err_c_no, "both verified")

    finally:
        cfg.save(orig_cfg)
        admin.req("POST", "/api/autostart", {"enabled": orig_auto_enabled})
        test_in_proj.unlink(missing_ok=True)

    print("\n===STAGE 6A SUMMARY===")
    print(f"Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("======================")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

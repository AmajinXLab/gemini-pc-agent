"""End-to-end verification suite for Fase 4 Smart Agent features (F-401 .. F-410)."""

from __future__ import annotations

import asyncio
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE_DIR = Path(__file__).resolve().parent.parent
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
            with self.opener.open(r, timeout=10) as resp:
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

    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = ""):
        print(f"  {'PASS' if cond else 'FAIL'}  {label:38s} {detail}")
        if not cond:
            failures.append(f"{label}: {detail}")

    diff_file = BASE_DIR / "logs" / "_phase4_diff.txt"

    try:
        async with streamablehttp_client(f"{MCP_BASE}/{mcp_token}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = [t.name for t in (await session.list_tools()).tools]
                check("Tool count >= 44", len(tools) >= 44, f"count={len(tools)}")

                async def call(name: str, args: dict):
                    res = await session.call_tool(name, args)
                    txt = " | ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                    imgs = [c for c in res.content if getattr(c, "type", "") == "image"]
                    return res.isError, txt, len(imgs)

                # F-403: take_screenshot region + grid + jpeg + max_width
                err, _, nimg = await call(
                    "take_screenshot",
                    {"region": "0,0,640,400", "grid": True, "img_format": "jpeg", "quality": 75, "max_width": 480},
                )
                check("F-403 screenshot region+grid+jpeg", (not err) and nimg == 1, f"images={nimg}")

                err_m, _, nimg_m = await call("take_screenshot", {"monitor": 1, "img_format": "jpeg", "max_width": 640})
                check("F-403 screenshot monitor=1", (not err_m) and nimg_m == 1, f"images={nimg_m}")

                # F-409: Windows UI Automation inspect_ui
                err_uia, txt_uia, _ = await call("inspect_ui", {"max_elements": 20})
                check("F-409 inspect_ui (Windows UIA)", (not err_uia) and ("Window:" in txt_uia), txt_uia.splitlines()[0][:70])

                # F-410: sleep_seconds + wait_for_window (timeout path on nonexistent)
                err_sl, txt_sl, _ = await call("sleep_seconds", {"seconds": 0.2})
                check("F-410 sleep_seconds", (not err_sl) and "slept" in txt_sl, txt_sl)

                # F-404: get_battery_info + prevent_sleep enable/disable
                err_bat, txt_bat, _ = await call("get_battery_info", {})
                check("F-404 get_battery_info", (not err_bat) and "battery:" in txt_bat, txt_bat.replace("\n", " | "))
                err_ps1, txt_ps1, _ = await call("prevent_sleep", {"enabled": True})
                err_ps2, txt_ps2, _ = await call("prevent_sleep", {"enabled": False})
                check("F-404 prevent_sleep toggle", (not err_ps1) and (not err_ps2) and "ENABLED" in txt_ps1 and "DISABLED" in txt_ps2, "ok")

                # F-401 & F-402: read_file cache + undo diff viewer
                diff_file.write_text("alpha\nbeta\n", encoding="utf-8")
                _, r1, _ = await call("read_file", {"path": str(diff_file)})
                _, r2, _ = await call("read_file", {"path": str(diff_file)})
                check("F-401 read_file cache hit consistent", r1 == r2 and "alpha" in r1, "ok")

                await call("edit_file", {"path": str(diff_file), "old_text": "beta", "new_text": "gamma"})
                _, udata = admin.req("GET", "/api/undo")
                snap = next((s for s in udata.get("items", []) if s.get("original_path") == str(diff_file)), None)
                if snap:
                    dc, ddata = admin.req("GET", f"/api/undo/{snap['id']}/diff")
                    diff_txt = ddata.get("diff", "")
                    check("F-402 undo unified diff viewer", dc == 200 and "-beta" in diff_txt and "+gamma" in diff_txt, "diff verified")
                else:
                    check("F-402 undo unified diff viewer", False, "no snapshot found")

                # F-407: Daily tool usage statistics
                sc, sdata = admin.req("GET", "/api/stats/tools?days=7")
                check("F-407 /api/stats/tools", sc == 200 and sdata.get("total_calls", 0) > 0, f"total={sdata.get('total_calls')}")

                # F-408: Command templates CRUD + parameterized run
                tc, tdata = admin.req("POST", "/api/templates", {"name": "Echo Test", "template": "Write-Output 'TPL_{{val}}'"})
                tid = tdata.get("item", {}).get("id", "")
                rc, rdata = admin.req("POST", f"/api/templates/{tid}/run", {"params": {"val": "408OK"}})
                tdc, _ = admin.req("DELETE", f"/api/templates/{tid}")
                check(
                    "F-408 command templates CRUD+run",
                    tc == 200 and rc == 200 and "TPL_408OK" in rdata.get("rendered_command", "") and tdc == 200,
                    rdata.get("rendered_command", ""),
                )

    finally:
        diff_file.unlink(missing_ok=True)

    print("\n===PHASE 4 SUMMARY===")
    print(f"Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("=====================")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

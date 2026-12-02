"""End-to-end verification suite for Stage 6B: Multi-App External MCP Hub (F-603)."""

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

DUMMY_STDIO_MCP = """
from mcp.server.fastmcp import FastMCP
m = FastMCP("DemoExt")
@m.tool()
def ping_ext(msg: str = "hi") -> str:
    return f"PONG: {msg}"
if __name__ == "__main__":
    m.run(transport="stdio")
"""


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
            with self.opener.open(r, timeout=20) as resp:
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

    dummy_script = BASE_DIR / "logs" / "_dummy_ext_mcp.py"
    dummy_script.write_text(DUMMY_STDIO_MCP.strip() + "\n", encoding="utf-8")
    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = ""):
        print(f"  {'PASS' if cond else 'FAIL'}  {label:42s} {detail}")
        if not cond:
            failures.append(f"{label}: {detail}")

    try:
        # 1. Register external stdio MCP server via Dashboard API
        sc, sdata = admin.req(
            "POST",
            "/api/mcp-servers",
            {
                "id": "demo_ext",
                "name": "Demo External App",
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(dummy_script)],
                "enabled": True,
            },
        )
        check("F-603 register external MCP server", sc == 200 and sdata.get("ok") is True, str(sdata.get("server", {}).get("id")))

        # 2. Test connection via Dashboard API
        tc, tdata = admin.req("POST", "/api/mcp-servers/demo_ext/test", {})
        check(
            "F-603 test external MCP connection",
            tc == 200 and tdata.get("ok") is True and "demo_ext__ping_ext" in tdata.get("tools", []),
            f"tools={tdata.get('tools')}",
        )

        # 3. Verify WindowsPCAgent exposes demo_ext__ping_ext & forwards call_tool live!
        async with streamablehttp_client(f"{MCP_BASE}/{mcp_token}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = [t.name for t in (await session.list_tools()).tools]
                check("F-603 list_tools includes external tool", "demo_ext__ping_ext" in names, f"total={len(names)}")

                res = await session.call_tool("demo_ext__ping_ext", {"msg": "from-gemini"})
                txt = " | ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                check("F-603 call_tool forwards to external MCP", (not res.isError) and "PONG: from-gemini" in txt, txt)

                # 4. Toggle OFF hides external tool immediately
                admin.req("POST", "/api/mcp-servers/demo_ext/toggle", {})
                names_off = [t.name for t in (await session.list_tools()).tools]
                check("F-603 toggle OFF removes external tool", "demo_ext__ping_ext" not in names_off, f"total={len(names_off)}")

    finally:
        admin.req("DELETE", "/api/mcp-servers/demo_ext")
        dummy_script.unlink(missing_ok=True)
        mcp_file = BASE_DIR / "mcp_servers.json"
        if mcp_file.exists():
            try:
                if not json.loads(mcp_file.read_text(encoding="utf-8")).get("servers"):
                    mcp_file.unlink(missing_ok=True)
            except Exception:
                pass

    print("\n===STAGE 6B SUMMARY===")
    print(f"Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("======================")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

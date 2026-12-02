"""End-to-end verification suite for Fase 3 Productivity features (F-301 .. F-310)."""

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
                raw = resp.read()
                ct = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(raw.decode("utf-8")) if "json" in ct else raw)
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

    test_edit = BASE_DIR / "logs" / "_phase3_edit.txt"
    mem_file = BASE_DIR / "memory.md"
    orig_mem = mem_file.read_text(encoding="utf-8") if mem_file.exists() else None
    exported_obs: Path | None = None

    try:
        async with streamablehttp_client(f"{MCP_BASE}/{mcp_token}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = [t.name for t in (await session.list_tools()).tools]
                check("Tool count >= 34", len(tools) >= 34, f"count={len(tools)}")

                async def call(name: str, args: dict):
                    res = await session.call_tool(name, args)
                    txt = " | ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                    imgs = [c for c in res.content if getattr(c, "type", "") == "image"]
                    return res.isError, txt, len(imgs)

                # F-310: edit_file + read_file line range + read_image
                test_edit.write_text("line1\nalpha\nline3\nline4\n", encoding="utf-8")
                err, txt, _ = await call(
                    "edit_file",
                    {"path": str(test_edit), "old_text": "alpha", "new_text": "beta"},
                )
                check("F-310 edit_file partial patch", (not err) and "beta" in test_edit.read_text(encoding="utf-8"), txt[:60])

                err, txt, _ = await call("read_file", {"path": str(test_edit), "start_line": 2, "end_line": 3})
                check("F-310 read_file line range", (not err) and "2: beta" in txt and "3: line3" in txt, txt.replace("\n", " ")[:70])

                shots = sorted((BASE_DIR / "shots").glob("*.png"))
                if shots:
                    err, _, nimg = await call("read_image", {"path": str(shots[-1])})
                    check("F-310 read_image returns MCP Image", (not err) and nimg == 1, f"images={nimg}")

                # F-305: start_job + get_job_output + list_jobs
                err, txt, _ = await call("start_job", {"command": "Write-Output 'JOB_PHASE3_OK'", "label": "test-p3"})
                job_id = txt.split("started ")[1].split()[0] if "started " in txt else ""
                check("F-305 start_job non-blocking", (not err) and job_id.startswith("job_"), f"id={job_id}")
                if job_id:
                    for _ in range(15):
                        await asyncio.sleep(0.3)
                        _, jtxt, _ = await call("get_job_output", {"job_id": job_id})
                        if "status: done" in jtxt:
                            break
                    check("F-305 get_job_output completed", "JOB_PHASE3_OK" in jtxt and "status: done" in jtxt, jtxt.splitlines()[0])

                # F-306: memory_write + memory_read + dashboard /api/memory
                err, _, _ = await call("memory_write", {"content": "# Test Memory\nPhase 3 OK", "append": False})
                err2, mtxt, _ = await call("memory_read", {})
                mc, mdata = admin.req("GET", "/api/memory")
                check("F-306 memory_read/write + API", (not err) and (not err2) and "Phase 3 OK" in mtxt and mc == 200 and "Phase 3 OK" in mdata.get("content", ""), "synced")

                # F-307: clipboard history
                await call("clipboard", {"action": "set", "text": "phase3-clip-entry"})
                err, htxt, _ = await call("clipboard_history", {"limit": 5})
                check("F-307 clipboard_history", (not err) and "phase3-clip-entry" in htxt, htxt.splitlines()[0][:65])

                # F-301: Prompts CRUD
                pc, pdata = admin.req("POST", "/api/prompts", {"title": "Test Prompt", "text": "Hello", "tags": ["test"]})
                pid = pdata.get("item", {}).get("id", "")
                gc, gdata = admin.req("GET", "/api/prompts")
                dc, _ = admin.req("DELETE", f"/api/prompts/{pid}")
                check("F-301 prompts CRUD", pc == 200 and gc == 200 and any(i["id"] == pid for i in gdata["items"]) and dc == 200, f"id={pid}")

                # F-302: Shots gallery list + fetch
                sc, sdata = admin.req("GET", "/api/shots")
                check("F-302 shots gallery API", sc == 200 and isinstance(sdata.get("items"), list), f"count={len(sdata.get('items', []))}")

                # F-303: Scheduled tasks CRUD
                tc, tdata = admin.req("POST", "/api/tasks", {"name": "Test Task", "command": "Write-Output 'T'", "schedule_type": "interval", "interval_minutes": 120})
                tid = tdata.get("item", {}).get("id", "")
                tdc, _ = admin.req("DELETE", f"/api/tasks/{tid}")
                check("F-303 scheduled tasks CRUD", tc == 200 and bool(tid) and tdc == 200, f"id={tid}")

                # F-308: Recent commands API
                cc, cdata = admin.req("GET", "/api/commands/recent")
                check("F-308 recent commands API", cc == 200 and isinstance(cdata.get("items"), list), f"count={len(cdata.get('items', []))}")

                # F-309: Export to Obsidian
                ec, edata = admin.req("POST", "/api/export/obsidian", {"limit": 10, "title": "Phase 3 Verification Export"})
                if ec == 200 and edata.get("path"):
                    exported_obs = Path(edata["path"])
                check("F-309 export session to Obsidian", ec == 200 and exported_obs is not None and exported_obs.exists(), str(exported_obs or edata))

    finally:
        test_edit.unlink(missing_ok=True)
        if orig_mem is None:
            mem_file.unlink(missing_ok=True)
        else:
            mem_file.write_text(orig_mem, encoding="utf-8")
        if exported_obs and exported_obs.exists():
            exported_obs.unlink(missing_ok=True)

    print("\n===PHASE 3 SUMMARY===")
    print(f"Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("=====================")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

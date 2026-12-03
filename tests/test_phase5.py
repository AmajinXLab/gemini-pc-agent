"""End-to-end verification suite for Fase 5 Integration features (F-501, F-502, F-503, F-507)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE_DIR = Path(__file__).resolve().parent.parent
MCP_BASE = "http://127.0.0.1:8767"


async def main() -> int:
    mcp_token = (BASE_DIR / "secret-token.txt").read_text(encoding="utf-8-sig").strip()
    failures: list[str] = []

    def check(label: str, cond: bool, detail: str = ""):
        print(f"  {'PASS' if cond else 'FAIL'}  {label:38s} {detail}")
        if not cond:
            failures.append(f"{label}: {detail}")

    async with streamablehttp_client(f"{MCP_BASE}/{mcp_token}/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = [t.name for t in (await session.list_tools()).tools]
            check("Tool count == 54", len(tools) == 54, f"count={len(tools)}")

            async def call(name: str, args: dict):
                res = await session.call_tool(name, args)
                txt = " | ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
                imgs = [c for c in res.content if getattr(c, "type", "") == "image"]
                return res.isError, txt, len(imgs)

            # F-501: Playwright browser automation against localhost dashboard
            err_file, txt_file, _ = await call("browser_open", {"url": (BASE_DIR / "secret-token.txt").as_uri()})
            check("F-501 block file:// URL", "only http://" in txt_file.lower(), txt_file[:70])

            err_op, txt_op, _ = await call("browser_open", {"url": "http://127.0.0.1:8768/"})
            check("F-501 browser_open localhost:8768", (not err_op) and "status=200" in txt_op, txt_op[:80])

            err_rd, txt_rd, _ = await call("browser_read", {"max_chars": 2000})
            check("F-501 browser_read DOM text", (not err_rd) and "Gemini PC Agent" in txt_rd, txt_rd.splitlines()[0][:70])

            err_sh, _, nimg = await call("browser_screenshot", {"full_page": False})
            check("F-501 browser_screenshot Image", (not err_sh) and nimg == 1, f"images={nimg}")

            err_cl, txt_cl, _ = await call("browser_close", {})
            check("F-501 browser_close", (not err_cl) and "closed" in txt_cl.lower(), txt_cl)

            # F-503: Git tools
            err_gs, txt_gs, _ = await call("git_status", {"repo_path": str(BASE_DIR)})
            check("F-503 git_status", (not err_gs) and "## " in txt_gs, txt_gs.splitlines()[0][:70])

            err_gb, txt_gb, _ = await call("git_branch", {"repo_path": str(BASE_DIR), "action": "list"})
            check("F-503 git_branch list", (not err_gb) and ("main" in txt_gb or "master" in txt_gb), txt_gb.splitlines()[0][:70])

            err_gd, _, _ = await call("git_diff", {"repo_path": str(BASE_DIR)})
            check("F-503 git_diff", not err_gd, "ok")

            # F-507: MCP Resources & Prompts
            resources = await session.list_resources()
            uris = [str(r.uri) for r in resources.resources]
            check(
                "F-507 list_resources (3 pc:// URIs)",
                all(u in uris for u in ("pc://system/summary", "pc://memory", "pc://logs/recent")),
                f"uris={uris}",
            )
            res_sys = await session.read_resource("pc://system/summary")
            sys_txt = " ".join(getattr(c, "text", "") for c in res_sys.contents)
            check("F-507 read pc://system/summary", "hostname:" in sys_txt, sys_txt.splitlines()[0][:70])

            prompts = await session.list_prompts()
            pnames = [p.name for p in prompts.prompts]
            check(
                "F-507 list_prompts (2 templates)",
                "daily_health_check" in pnames and "safe_workspace_cleanup" in pnames,
                f"prompts={pnames}",
            )
            gp = await session.get_prompt("daily_health_check")
            check("F-507 get_prompt daily_health_check", len(gp.messages) >= 1, "ok")

    print("\n===PHASE 5 SUMMARY===")
    print(f"Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("=====================")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

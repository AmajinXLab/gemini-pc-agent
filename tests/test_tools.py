"""Smoke-test every tool of the WindowsPCAgent MCP server over Streamable HTTP."""

import asyncio
import json
import sys

from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE_DIR = Path(__file__).resolve().parent.parent
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8767/mcp"


async def main() -> int:
    failures = []
    async with streamablehttp_client(URL) as (read, write, _):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print("server:", init.serverInfo.name, init.serverInfo.version)

            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print(f"tools ({len(names)}):", ", ".join(names))

            async def call(name, args):
                res = await session.call_tool(name, args)
                err = res.isError
                text = " | ".join(
                    c.text for c in res.content if getattr(c, "type", "") == "text"
                )
                imgs = [c for c in res.content if getattr(c, "type", "") == "image"]
                return err, text, len(imgs)

            checks = [
                ("get_system_info", {}),
                ("list_directory", {"path": str(BASE_DIR), "recursive": True}),
                ("read_file", {"path": str(BASE_DIR / "server.py"), "max_bytes": 400}),
                ("write_file", {"path": str(BASE_DIR / "logs" / "_test.txt"), "content": "hello-agent"}),
                ("read_file", {"path": str(BASE_DIR / "logs" / "_test.txt")}),
                ("search_files", {"query": "server.py", "root": str(BASE_DIR)}),
                ("run_command", {"command": "Write-Output 'PS_OK'; $PSVersionTable.PSVersion.ToString()"}),
                ("run_command", {"command": "echo CMD_OK", "shell": "cmd"}),
                ("list_processes", {"name_filter": "python"}),
                ("get_screen_info", {}),
                ("take_screenshot", {}),
                ("list_windows", {}),
                ("clipboard", {"action": "get"}),
                ("clipboard", {"action": "set", "text": "gemini-agent-test"}),
                ("mouse_move", {"x": 400, "y": 300}),
                ("mouse_scroll", {"clicks": 1}),
                ("press_key", {"key": "f5"}),
                ("move_path", {"source": str(BASE_DIR / "logs" / "_test.txt"), "destination": str(BASE_DIR / "logs" / "_test2.txt")}),
                ("delete_path", {"path": str(BASE_DIR / "logs" / "_test2.txt")}),
                ("open_application", {"target": "notepad.exe"}),
            ]

            print("\n--- tool calls ---")
            for name, args in checks:
                if name not in names:
                    failures.append(f"{name}: NOT REGISTERED")
                    print(f"  {name:22s} MISSING")
                    continue
                try:
                    err, text, nimg = await call(name, args)
                except Exception as exc:
                    failures.append(f"{name}: EXCEPTION {exc}")
                    print(f"  {name:22s} EXCEPTION {exc}")
                    continue
                status = "ERR " if err else "OK  "
                snippet = text.replace("\n", " ")[:150]
                extra = f" [+{nimg} image]" if nimg else ""
                print(f"  {name:22s} {status}{snippet}{extra}")
                if err:
                    failures.append(f"{name}: isError -> {snippet}")

    print("\n===SUMMARY===")
    print(f"Tested: {len(checks)}  Failures: {len(failures)}")
    for f in failures:
        print("  FAIL:", f)
    print("=============")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

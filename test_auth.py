"""Verify that the MCP endpoint enforces the shared secret correctly.

Tests, in order:
  1. no token          -> must be rejected
  2. wrong token       -> must be rejected
  3. token in path     -> must succeed
  4. token in query    -> must succeed
  5. token in header   -> must succeed
"""

import asyncio
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = sys.argv[1].rstrip("/")
TOKEN = sys.argv[2]


async def probe(url: str, headers: dict | None = None) -> tuple[bool, str]:
    try:
        async with streamablehttp_client(url, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                return True, f"{len(tools.tools)} tools"
    except Exception as exc:
        return False, type(exc).__name__ + ": " + str(exc)[:110]


async def main() -> int:
    cases = [
        ("no token", f"{BASE}/mcp", None, False),
        ("wrong token", f"{BASE}/mcp?token=wrong-token-value", None, False),
        ("token in PATH", f"{BASE}/{TOKEN}/mcp", None, True),
        ("token in QUERY", f"{BASE}/mcp?token={TOKEN}", None, True),
        ("token in HEADER", f"{BASE}/mcp", {"Authorization": f"Bearer {TOKEN}"}, True),
    ]

    print("===SUMMARY===")
    failures = 0
    for label, url, headers, should_pass in cases:
        ok, detail = await probe(url, headers)
        verdict = "PASS" if ok == should_pass else "FAIL"
        if ok != should_pass:
            failures += 1
        print(f"  {verdict}  {label:16s} -> {'accepted' if ok else 'rejected'}  ({detail})")

    print(f"Failures: {failures}")
    print("=============")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

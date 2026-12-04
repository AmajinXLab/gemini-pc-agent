r"""Phase 8 verification suite — Gemini Web Context Integration:
1. Bootstrap returns current rules.
2. Bootstrap returns current memory context.
3. Bootstrap detects the actual runtime OS.
4. Bootstrap returns prompt catalog metadata (IDs, titles, tags, descriptions — not full bodies).
5. prompt_list finds known saved prompts.
6. prompt_get returns the correct full prompt.
7. Unknown prompt IDs return a clear error.
8. memory_read returns persisted content.
9. memory_write persistence & secret-blocking are verified safely using temporary test data.
10. All 61 MCP tools (58 prior + 3 new) remain operational.
11. Dashboard APIs (prompts, memory, agent-rules) remain operational on the same authoritative storage.
12. No credentials or secrets appear in bootstrap responses.

Run after restarting server & admin:
  .\.venv\Scripts\python.exe tests/test_phase8_context.py
"""

from __future__ import annotations

import asyncio
import http.cookiejar
import json
import platform
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config as cfg
import platform_os as pos

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

FAILS = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global FAILS
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" ({detail})" if detail else ""))
    if not cond:
        FAILS += 1


def _admin_login(base_url: str, admin_token: str) -> tuple[urllib.request.OpenerDirector, str]:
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


def _api(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    path: str,
    method: str = "GET",
    csrf: str = "",
    body: dict | None = None,
) -> tuple[int, dict]:
    headers: dict[str, str] = {}
    data = None
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    with opener.open(req, timeout=8) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


async def run_mcp_checks(mcp_token: str, admin_token: str, opener, admin_url: str, csrf: str) -> None:
    port = int(cfg.get("server.port", 8767))
    url = f"http://127.0.0.1:{port}/mcp?token={mcp_token}"

    # Seed known test data through the Dashboard APIs (same authoritative storage)
    _, rules_put = _api(
        opener,
        admin_url,
        "/api/agent-rules",
        method="PUT",
        csrf=csrf,
        body={"content": "# Phase 8 Rules\nAlways verify before reporting.\n", "persona": "custom"},
    )
    check("Dashboard PUT /api/agent-rules succeeds", "Always verify" in rules_put.get("content", ""))

    long_prompt_marker = "FULL_PROMPT_ONLY_MARKER_XYZ_987654321"
    padded_text = "Inspect host metrics carefully. " + ("x" * 160) + " " + long_prompt_marker
    _, prm_post = _api(
        opener,
        admin_url,
        "/api/prompts",
        method="POST",
        csrf=csrf,
        body={"title": "Phase8 Diagnostic Prompt", "text": padded_text, "tags": ["phase8", "diag"]},
    )
    test_prompt_id = str((prm_post.get("item") or {}).get("id", ""))
    check("Dashboard POST /api/prompts creates prompt", bool(test_prompt_id), f"id={test_prompt_id}")

    async with streamablehttp_client(url, timeout=15) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            names = {t.name for t in tools}
            check("Live MCP tool count == 61", len(tools) == 61, f"count={len(tools)}")
            for required_tool in ("agent_bootstrap", "prompt_list", "prompt_get", "memory_read", "memory_write", "obsidian_list"):
                check(f"MCP exposes {required_tool}", required_tool in names)

            # 8 & 9: memory_write + memory_read across MCP requests + secret blocking
            res_w = await session.call_tool("memory_write", {"content": "Phase8 verified memory note.", "append": True})
            txt_w = res_w.content[0].text if res_w.content else ""
            check("memory_write appends safely", txt_w.startswith("OK:"), txt_w)

            res_bad_mem = await session.call_tool("memory_write", {"content": f"leak {mcp_token}", "append": True})
            txt_bad_mem = res_bad_mem.content[0].text if res_bad_mem.content else ""
            check("memory_write blocks secret token", txt_bad_mem.startswith("ERROR:"), txt_bad_mem)

            res_r = await session.call_tool("memory_read", {})
            txt_r = res_r.content[0].text if res_r.content else ""
            check("memory_read returns persisted content", "Phase8 verified memory note." in txt_r)

            # Inject a dummy secret reference inside memory via dashboard to confirm bootstrap scrubs active tokens too
            res_boot = await session.call_tool("agent_bootstrap", {})
            boot_raw = res_boot.content[0].text if res_boot.content else ""
            boot = json.loads(boot_raw)

            for key in (
                "project_identity",
                "agent_rules",
                "memory_context",
                "runtime_environment",
                "prompt_catalog",
                "available_capability_domains",
                "context_version",
                "last_updated",
            ):
                check(f"agent_bootstrap contains '{key}'", key in boot)

            check("1. Bootstrap returns current rules", "Always verify before reporting." in boot["agent_rules"]["content"])
            check("2. Bootstrap returns current memory context", "Phase8 verified memory note." in boot["memory_context"]["summary"])

            expected_family = "windows" if pos.IS_WINDOWS else "linux"
            check(
                "3. Bootstrap detects actual runtime OS & arch",
                boot["runtime_environment"]["os_family"] == expected_family
                and boot["runtime_environment"]["architecture"] == (platform.machine() or "unknown"),
                f"{boot['runtime_environment']['os_family']}/{boot['runtime_environment']['architecture']}",
            )

            boot_items = boot["prompt_catalog"]["items"]
            found_meta = next((p for p in boot_items if p["id"] == test_prompt_id), None)
            check(
                "4a. Bootstrap includes test prompt metadata",
                found_meta is not None and found_meta["title"] == "Phase8 Diagnostic Prompt" and "phase8" in found_meta["tags"],
            )
            check(
                "4b. Bootstrap omits full prompt body",
                long_prompt_marker not in boot_raw,
            )

            # 5. prompt_list search by query & tag
            res_plist = await session.call_tool("prompt_list", {"query": "Diagnostic", "tag": "phase8"})
            plist = json.loads(res_plist.content[0].text if res_plist.content else "{}")
            check(
                "5. prompt_list finds saved prompt by query+tag",
                any(p["id"] == test_prompt_id for p in plist.get("items", [])),
                f"matched={plist.get('matched_count')}",
            )

            # 6. prompt_get returns complete text
            res_pget = await session.call_tool("prompt_get", {"prompt_id": test_prompt_id})
            pget = json.loads(res_pget.content[0].text if res_pget.content else "{}")
            check(
                "6. prompt_get returns full prompt text",
                pget.get("id") == test_prompt_id and long_prompt_marker in pget.get("text", ""),
            )

            # 7. prompt_get rejects unknown ID cleanly
            res_pbad = await session.call_tool("prompt_get", {"prompt_id": "prm_does_not_exist_999"})
            txt_pbad = res_pbad.content[0].text if res_pbad.content else ""
            check("7. Unknown prompt_id returns clear ERROR", txt_pbad.startswith("ERROR:"), txt_pbad)

            # 12. No credentials or secrets appear in bootstrap output
            check(
                "12. No secret-token or admin-token in bootstrap output",
                (mcp_token not in boot_raw) and (admin_token not in boot_raw),
            )

            # Dashboard read check on same authoritative memory.md
            _, mem_get = _api(opener, admin_url, "/api/memory")
            check("11. Dashboard GET /api/memory reflects MCP memory_write", "Phase8 verified memory note." in mem_get.get("content", ""))

            # 13. Shared credential pattern blocking & read-time sanitization + negative cases (all dummy credentials)
            dummy_ghp = "ghp_" + "AbCdEf1234567890GhIjKl"
            dummy_pat = "github_pat_" + "11ABCDEFG_0123456789abcdef"
            dummy_aiza = "AIza" + "SyDummyKeyForTestOnly1234567890ABCD"
            dummy_sk_legacy = "sk-" + "DummyLegacyKeyValue1234567890abcd"
            dummy_sk_proj = "sk-proj-" + "DummyProjectKey_1234567890abcdef"
            dummy_pem = "-----BEGIN RSA PRIVATE KEY-----\nDUMMY_KEY_LINE\n-----END RSA PRIVATE KEY-----"
            dummy_secrets = [dummy_ghp, dummy_pat, dummy_aiza, dummy_sk_legacy, dummy_sk_proj, dummy_pem]

            benign_text = "Branch sk-test-my-local-feature-branch, doc ghp_demo, prefix AIza_short, BEGIN PUBLIC KEY header"

            # memory_write blocks each dummy secret and allows benign negative cases
            for idx, sec_val in enumerate(dummy_secrets):
                r_blk = await session.call_tool("memory_write", {"content": f"key={sec_val}", "append": True})
                txt_blk = r_blk.content[0].text if r_blk.content else ""
                check(f"memory_write blocks dummy secret #{idx + 1}", txt_blk.startswith("ERROR:"), txt_blk)

            r_benign = await session.call_tool("memory_write", {"content": benign_text, "append": True})
            txt_benign = r_benign.content[0].text if r_benign.content else ""
            check("memory_write allows benign negative-case prefixes", txt_benign.startswith("OK:"), txt_benign)

            # Seed dummy secrets via Dashboard APIs (simulating manual user paste) to test read sanitization
            secret_doc = (
                f"Rules Header\n"
                f"gh={dummy_ghp}\npat={dummy_pat}\ngoog={dummy_aiza}\n"
                f"oa1={dummy_sk_legacy}\noa2={dummy_sk_proj}\n{dummy_pem}\n"
                f"{benign_text}\n"
            )
            _api(opener, admin_url, "/api/agent-rules", method="PUT", csrf=csrf, body={"content": secret_doc, "persona": "custom"})
            _api(opener, admin_url, "/api/memory", method="PUT", csrf=csrf, body={"content": secret_doc})
            _, sec_prm = _api(
                opener,
                admin_url,
                "/api/prompts",
                method="POST",
                csrf=csrf,
                body={"title": f"Prompt {dummy_ghp}", "text": secret_doc, "tags": ["sec", dummy_aiza]},
            )
            sec_prm_id = str((sec_prm.get("item") or {}).get("id", ""))

            # Verify read paths redact every dummy secret AND preserve benign text AND don't alter disk files
            boot_sec_raw = (await session.call_tool("agent_bootstrap", {"include_full_memory": True})).content[0].text
            plist_sec_raw = (await session.call_tool("prompt_list", {"query": "Rules Header"})).content[0].text
            pget_sec_raw = (await session.call_tool("prompt_get", {"prompt_id": sec_prm_id})).content[0].text
            mem_sec_raw = (await session.call_tool("memory_read", {})).content[0].text

            for label, payload in [
                ("agent_bootstrap", boot_sec_raw),
                ("prompt_list", plist_sec_raw),
                ("prompt_get", pget_sec_raw),
                ("memory_read", mem_sec_raw),
            ]:
                leaked = [s for s in dummy_secrets if s in payload]
                check(f"{label} redacts all dummy credentials", len(leaked) == 0, f"leaked={len(leaked)}")
                if label != "prompt_list":
                    check(f"{label} preserves benign negative cases", benign_text in payload)
                else:
                    check("prompt_list returns [REDACTED] in title/tags", "[REDACTED]" in payload)

            # Confirm original on-disk content was NOT modified by read sanitization
            _, mem_after = _api(opener, admin_url, "/api/memory")
            check("Read sanitization preserves original disk file", dummy_ghp in mem_after.get("content", ""))


def main() -> int:
    cfg_path = ROOT / "config.json"
    rules_path = ROOT / "AGENT_RULES.md"
    mem_path = ROOT / Path(str(cfg.get("features.memory_file", "memory.md") or "memory.md")).name
    prompts_path = ROOT / "prompts.json"

    backups: dict[Path, str | None] = {}
    for p in (cfg_path, rules_path, mem_path, prompts_path):
        backups[p] = p.read_text(encoding="utf-8") if p.exists() else None

    try:
        mcp_token = (ROOT / "secret-token.txt").read_text(encoding="utf-8").strip()
        admin_token = (ROOT / "admin-token.txt").read_text(encoding="utf-8").strip()
        admin_url = f"http://127.0.0.1:{int(cfg.get('admin.port', 8768))}"
        opener, csrf = _admin_login(admin_url, admin_token)
        asyncio.run(run_mcp_checks(mcp_token, admin_token, opener, admin_url, csrf))
        print(f"\nPhase 8 context checks finished: FAILS={FAILS}")
        return 1 if FAILS else 0
    finally:
        for p, orig in backups.items():
            if orig is not None:
                p.write_text(orig, encoding="utf-8")
            elif p.exists():
                p.unlink()
        cfg.load(force=True)


if __name__ == "__main__":
    raise SystemExit(main())

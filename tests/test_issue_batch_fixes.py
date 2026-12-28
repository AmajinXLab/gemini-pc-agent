"""Isolated regression suite for Issues #17, #18, #20, and #21 (Batch A + Batch B).

Covers:
  T1 (#21a) - PolicyFastMCP.add_tool() thread-offload keeps schemas intact and prevents event-loop freeze;
              async sleep_seconds / wait_for_window caps (10s / 12s)
  T2 (#21b) - Loopback proxy bypass in platform_os, watchdog, admin, doctor
  T3 (#17)  - start.ps1 and start.sh only stop cloudflared when mode == cloudflare
  T4 (#18)  - Multi-line/large PowerShell UTF-8 BOM temp .ps1 lifecycle + default PYTHONIOENCODING=utf-8
  T5 (#20)  - agent_brain URI typo (pc://memory), take_screenshot [Image, TextContent] metadata,
              actions.log truncation/duration_ms/exit_code/status & opt-in log_read_only_tools
  T0        - Zero production runtime delta

Run safely isolated:
    .venv/bin/python3 -u tests/test_issue_batch_fixes.py
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from mcp.types import ImageContent, TextContent
from PIL import Image as PILImage

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin
import agent_brain
import config as cfg
import doctor
import platform_os as pos
import process_supervisor
import security
import server as mcp_server
import watchdog
from tests._isolated_harness import (
    isolated_agent_sandbox,
    snapshot_production_state,
    verify_zero_production_delta,
)
from tools import window_ext

FAILS = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global FAILS
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" ({detail})" if detail else ""))
    if not cond:
        FAILS += 1


async def test_t1_nonblocking_and_caps(env: dict) -> None:
    probe_mcp = mcp_server.PolicyFastMCP("probe-t1")
    main_tid = threading.get_ident()

    @probe_mcp.tool(structured_output=False)
    def blocking_sync(label: str, count: int = 1) -> str:
        time.sleep(0.35)
        return f"{label}:{count}:{threading.get_ident()}"

    with (
        mock.patch.object(security, "effective_policy", return_value="allow"),
        mock.patch.object(mcp_server.capabilities, "is_tool_available", return_value=(True, "")),
        mock.patch.object(security, "check_access_scope", side_effect=lambda n, a: (True, "", a)),
    ):
        tools = await probe_mcp.list_tools()
        t_spec = next((t for t in tools if t.name == "blocking_sync"), None)
        props = (t_spec.inputSchema.get("properties") or {}) if t_spec else {}
        check(
            "T1: PolicyFastMCP.add_tool preserves original inputSchema",
            t_spec is not None and "label" in props and "count" in props and props["count"].get("default") == 1,
            str(props),
        )

        ticks = 0
        stop = False

        async def ticker() -> None:
            nonlocal ticks
            while not stop:
                await asyncio.sleep(0.03)
                ticks += 1

        tk = asyncio.create_task(ticker())
        await asyncio.sleep(0.02)
        b0 = ticks
        res = await probe_mcp.call_tool("blocking_sync", {"label": "ok", "count": 3})
        b1 = ticks
        stop = True
        await tk

    text = res[0].text if isinstance(res, list) else str(res)
    worker_tid = int(text.rsplit(":", 1)[-1]) if ":" in text else main_tid
    check(
        "T1: sync tool executes on worker thread without freezing event loop",
        text.startswith("ok:3:") and worker_tid != main_tid and (b1 - b0) >= 3,
        f"worker_same={worker_tid == main_tid} ticks={b1 - b0} text={text}",
    )

    # Verify async sleep_seconds works for short sleep and caps at 10s
    w_mcp = mcp_server.PolicyFastMCP("probe-win")
    window_ext.register(w_mcp)
    sl_res = await w_mcp.call_tool("sleep_seconds", {"seconds": 0.1})
    sl_txt = sl_res[0].text if isinstance(sl_res, list) else str(sl_res)
    check("T1: async sleep_seconds(0.1) succeeds", "slept 0.10s" in sl_txt, sl_txt)

    slept_args: list[float] = []

    async def fake_sleep(dur: float) -> None:
        slept_args.append(float(dur))

    with mock.patch.object(window_ext.asyncio, "sleep", side_effect=fake_sleep):
        cap_res = await w_mcp.call_tool("sleep_seconds", {"seconds": 25})
        cap_txt = cap_res[0].text if isinstance(cap_res, list) else str(cap_res)
        check(
            "T1: sleep_seconds(25) caps duration at 10.0s with guidance",
            slept_args == [10.0] and "capped at 10s" in cap_txt,
            f"slept={slept_args} text={cap_txt}",
        )

    # Verify wait_for_window is async and caps timeout at 12s
    wf_fn = w_mcp._tool_manager._tools["wait_for_window"].fn
    check("T1: wait_for_window is async", inspect.iscoroutinefunction(wf_fn))
    tick_now = [0.0]

    def fake_mono() -> float:
        return tick_now[0]

    async def fake_wf_sleep(dur: float) -> None:
        tick_now[0] += float(dur)

    with (
        mock.patch.object(mcp_server.capabilities, "is_tool_available", return_value=(True, "")),
        mock.patch.object(security, "check_access_scope", side_effect=lambda n, a: (True, "", a)),
        mock.patch.object(window_ext, "_find_window", return_value=None),
        mock.patch.object(window_ext.time, "monotonic", side_effect=fake_mono),
        mock.patch.object(window_ext.asyncio, "sleep", side_effect=fake_wf_sleep),
    ):
        wf_res = await w_mcp.call_tool("wait_for_window", {"title_filter": "NeverExists", "timeout": 120})
        wf_txt = wf_res[0].text if isinstance(wf_res, list) else str(wf_res)
        check(
            "T1: wait_for_window(120) caps timeout at 12s",
            "within 12s" in wf_txt and "capped at 12s" in wf_txt and 11.9 <= tick_now[0] <= 13.0,
            f"elapsed={tick_now[0]:.2f} text={wf_txt}",
        )

    # A single enumeration can outlast the deadline, even if it eventually finds a match.
    loop = asyncio.get_running_loop()

    async def check_slow_probe(cancel: bool) -> None:
        started = asyncio.Event()
        release = threading.Event()
        finished = threading.Event()

        def slow_probe(title: str) -> dict:
            loop.call_soon_threadsafe(started.set)
            release.wait(timeout=3)
            finished.set()
            return {"title": title, "left": 0, "top": 0, "width": 1, "height": 1}

        with mock.patch.object(window_ext, "_find_window", slow_probe):
            task = asyncio.create_task(wf_fn("Late", timeout=1))
            try:
                async with asyncio.timeout(5):
                    await started.wait()
                    if cancel:
                        task.cancel()
                    (result,) = await asyncio.gather(task, return_exceptions=True)
                    check("T1: window wait ends before the probe returns", not finished.is_set())
            finally:
                release.set()
        if cancel:
            check("T1: window wait propagates cancellation", task.cancelled(), str(result))
        else:
            check(
                "T1: a slow window probe cannot return a late match",
                isinstance(result, str) and result.startswith("TIMEOUT:") and "within 1s" in result,
                str(result),
            )

    await check_slow_probe(cancel=False)
    await check_slow_probe(cancel=True)

    probe_error = TimeoutError("window enumeration failed")
    with mock.patch.object(window_ext, "_find_window", side_effect=probe_error):
        (result,) = await asyncio.gather(wf_fn("Missing", timeout=1), return_exceptions=True)
    check(
        "T1: window probe errors propagate unchanged",
        type(result) is TimeoutError and result.args == probe_error.args,
        str(result),
    )


def test_t2_loopback_proxy_bypass() -> None:
    check("T2: is_loopback_url identifies localhost/127.0.0.1/::1", all(
        pos.is_loopback_url(u)
        for u in (
            "http://127.0.0.1:8767/health",
            "http://localhost:8768/health",
            "http://[::1]:8767/health",
        )
    ))
    check("T2: is_loopback_url rejects non-loopback hosts", not any(
        pos.is_loopback_url(u)
        for u in (
            "https://example.com/health",
            "http://10.0.0.1:8767/health",
        )
    ))

    class _OkHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "http://example.com/blocked")
                self.end_headers()
                return
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args) -> None:  # noqa: A002
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _OkHandler)
    port = int(srv.server_address[1])
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        broken_proxy = "http://127.0.0.1:1"
        with mock.patch.dict(os.environ, {"HTTP_PROXY": broken_proxy, "http_proxy": broken_proxy, "NO_PROXY": "", "no_proxy": ""}, clear=False):
            check("T2: watchdog.http_health_alive bypasses broken system proxy", watchdog.http_health_alive(port, timeout=2.0))
            adm_res = admin._probe_url(f"http://127.0.0.1:{port}/health", timeout=2.0)
            check("T2: admin._probe_url bypasses broken system proxy", bool(adm_res.get("ok")), str(adm_res))
            doc_res = doctor._default_http_probe(f"http://127.0.0.1:{port}/health", timeout=2.0)
            check("T2: doctor._default_http_probe bypasses broken system proxy", bool(doc_res.get("ok")), str(doc_res))
            redir_blocked = False
            try:
                pos.urlopen_loopback_safe(f"http://127.0.0.1:{port}/redir", timeout=2.0)
            except Exception as exc:
                redir_blocked = "non-loopback" in str(exc).lower()
            check("T2: urlopen_loopback_safe refuses redirect to non-loopback target", redir_blocked)
    finally:
        srv.shutdown()
        srv.server_close()

    sh_text = (ROOT / "start.sh").read_text(encoding="utf-8")
    check(
        "T2: start.sh probe_http bypasses proxy for loopback",
        "ProxyHandler({})" in sh_text and "is_loopback" in sh_text,
    )


def test_t3_shared_cloudflared_guard() -> None:
    ps1_text = (ROOT / "start.ps1").read_text(encoding="utf-8")
    check(
        "T3: start.ps1 Stop-Agent only passes -IncludeTunnel in cloudflare mode",
        'Stop-ProcessesGracefully -IncludeTunnel:($Mode -eq "cloudflare") -VerboseOutput' in ps1_text,
    )
    check(
        "T3: start.ps1 pre-start only passes -IncludeTunnel in cloudflare mode",
        'Stop-ProcessesGracefully -IncludeTunnel:($Mode -eq "cloudflare")' in ps1_text
        and 'Stop-ProcessesGracefully -IncludeTunnel:($Mode -ne "tailscale")' not in ps1_text
        and "Stop-ProcessesGracefully -IncludeTunnel -VerboseOutput" not in ps1_text,
    )
    sh_text = (ROOT / "start.sh").read_text(encoding="utf-8")
    check(
        "T3: start.sh stop_processes only matches cloudflared when MODE==cloudflare",
        'if [[ "$MODE" == "cloudflare" ]]; then' in sh_text,
    )


def test_t4_powershell_temp_script_and_pythonioencoding(env: dict) -> None:
    check("T4: short single-line PS stays inline", not pos.needs_powershell_script_file("Write-Output 'hi'"))
    check("T4: multi-line PS uses temp script file", pos.needs_powershell_script_file("Write-Output 'a'\nWrite-Output 'b'"))
    check("T4: large single-line PS (>1024 chars) uses temp script file", pos.needs_powershell_script_file("x" * 1200))

    script_dir = env["runtime"] / "logs"
    argv, script_path = pos.prepare_windows_powershell_script("Write-Output 'ok'\nWrite-Output '2'", script_dir, "job_test_1")
    try:
        raw = script_path.read_bytes()
        decoded = raw.decode("utf-8-sig")
        check(
            "T4: prepare_windows_powershell_script writes UTF-8 BOM and uses -File",
            raw.startswith(b"\xef\xbb\xbf")
            and argv[-2:] == ["-File", str(script_path)]
            and "[Console]::OutputEncoding" in decoded
            and "$OutputEncoding" in decoded
            and "Write-Output '2'" in decoded,
            f"argv={argv}",
        )
    finally:
        script_path.unlink(missing_ok=True)

    sup = env["supervisor"]
    # Verify PYTHONIOENCODING=utf-8 is set by default on jobs
    meta = sup.start_job(
        f"{sys.executable} -c \"import os; print(os.environ.get('PYTHONIOENCODING', ''))\"",
        shell="bash" if not pos.IS_WINDOWS else "powershell",
        cwd=str(env["workspace"]),
        check_security=False,
    )
    snap = sup.wait_job_sync(meta["id"], timeout=5.0)
    check(
        "T4: ProcessSupervisor sets default PYTHONIOENCODING=utf-8",
        snap is not None and snap.get("exit_code") == 0 and "utf-8" in (snap.get("stdout") or "").lower(),
        str(snap),
    )

    # Verify Windows temp .ps1 cleanup on job completion and early cancel
    fake_ps = env["runtime"] / "logs" / ".ps_fake_done.ps1"
    fake_ps.write_text("Write-Output 'done'\n", encoding="utf-8-sig")
    fake_job = process_supervisor._ManagedJob(
        job_id="fake_done",
        label="fake",
        command="Write-Output 'done'",
        shell="powershell",
        cwd=str(env["workspace"]),
        argv=[sys.executable, "-c", "print('ok')"],
        env=pos.filter_subprocess_env({"PYTHONIOENCODING": "utf-8"}),
        hard_timeout=5,
        log_path=env["runtime"] / "logs" / "fake_done.log",
        temp_script_path=fake_ps,
    )
    process_supervisor.ProcessSupervisor._cleanup_job_temp_script(fake_job)
    check("T4: _cleanup_job_temp_script removes script file and clears reference", not fake_ps.exists() and fake_job.temp_script_path is None)

    # Test real Windows-mode branch in start_job using mocked IS_WINDOWS + fast python argv
    win_script_holder: list[Path] = []
    orig_prep = pos.prepare_windows_powershell_script

    def _mock_prep(cmd: str, sdir: Path, jid: str):
        _, sp = orig_prep(cmd, sdir, jid)
        win_script_holder.append(sp)
        return [sys.executable, "-c", "import time; time.sleep(0.15); print('ps_ok')"], sp

    with (
        mock.patch.object(pos, "IS_WINDOWS", True),
        mock.patch.object(pos, "prepare_windows_powershell_script", side_effect=_mock_prep),
        mock.patch.object(pos, "subprocess_popen_kwargs", return_value={"start_new_session": True} if sys.platform != "win32" else {}),
        mock.patch.object(process_supervisor, "_WinJobObject", side_effect=lambda: mock.MagicMock()),
    ):
        meta_ps = sup.start_job("Write-Output 'line1'\nWrite-Output 'line2'", shell="powershell", cwd=str(env["workspace"]), check_security=False)
        created_sp = win_script_holder[0] if win_script_holder else None
        check("T4: multi-line PS job retains temp .ps1 while running", created_sp is not None and created_sp.exists())
        snap_ps = sup.wait_job_sync(meta_ps["id"], timeout=5.0)
    check(
        "T4: multi-line PS job deletes temp .ps1 after completion",
        snap_ps is not None and snap_ps.get("status") == "succeeded" and created_sp is not None and not created_sp.exists(),
        f"snap={snap_ps and snap_ps.get('status')} exists={created_sp and created_sp.exists()}",
    )


async def test_t5_issue20_enhancements(env: dict) -> None:
    # 1. agent_brain pc://memory typo fix
    mem_path = env["runtime"] / "memory.md"
    mem_path.write_text("note line\n" * 300, encoding="utf-8")
    instr = agent_brain.build_mcp_instructions()
    check(
        "T5: agent_brain truncation references pc://memory (not pc://memory/notes)",
        "pc://memory)" in instr and "pc://memory/notes" not in instr,
    )

    # 2. sanitize_log_detail bounds 28KB lines
    long_line = security.sanitize_log_detail("x" * 28_000)
    check(
        "T5: sanitize_log_detail truncates oversized audit lines",
        len(long_line) < 700 and "[truncated " in long_line,
        f"len={len(long_line)}",
    )

    # 3. take_screenshot returns [ImageContent, TextContent] with metadata
    fake_img = PILImage.new("RGB", (10, 8), color=(20, 40, 60))
    with (
        mock.patch.object(mcp_server.capabilities, "is_tool_available", return_value=(True, "")),
        mock.patch.object(security, "check_access_scope", side_effect=lambda n, a: (True, "", a)),
        mock.patch.object(mcp_server, "SHOTS_DIR", env["runtime"] / "shots"),
        mock.patch.object(mcp_server, "_require_session", return_value=None),
        mock.patch.object(pos, "take_screenshot_pil", return_value=fake_img),
    ):
        shot_res = await mcp_server.mcp.call_tool("take_screenshot", {})
        blocks = shot_res[0] if isinstance(shot_res, tuple) else shot_res
        has_img = any(isinstance(b, ImageContent) for b in blocks)
        texts = [b.text for b in blocks if isinstance(b, TextContent)]
        check(
            "T5: take_screenshot returns ImageContent + TextContent metadata",
            has_img and bool(texts) and "10x8" in texts[0] and "png" in texts[0] and "bytes" in texts[0],
            f"types={[type(b).__name__ for b in blocks]} texts={texts}",
        )

    # 4. run_command writes structured telemetry to actions.log
    action_log = env["action_log"]
    action_log.write_text("", encoding="utf-8")
    run_args = {"command": "echo TELEMETRY_OK", "cwd": str(env["workspace"])}
    if pos.IS_WINDOWS:
        # Avoid windows-latest PowerShell 5.1 cmdlet module-load cold latency (~28s > 8s soft timeout)
        run_args["shell"] = "cmd"
    await mcp_server.mcp.call_tool("run_command", run_args)
    log_txt = action_log.read_text(encoding="utf-8")
    check(
        "T5: run_command logs status, exit_code, duration_ms, and job_id",
        "run_command ::" in log_txt and "status=succeeded" in log_txt and "exit_code=0" in log_txt and "duration_ms=" in log_txt and "job_id=" in log_txt,
        log_txt.strip(),
    )

    # 5. security.log_read_only_tools default False vs True
    action_log.write_text("", encoding="utf-8")
    await mcp_server.mcp.call_tool("get_system_info", {})
    log_off = action_log.read_text(encoding="utf-8")
    check("T5: read-only tools not logged when log_read_only_tools=False", "ro:get_system_info" not in log_off, log_off)

    cfg.set_value("security.log_read_only_tools", True)
    await mcp_server.mcp.call_tool("get_system_info", {})
    log_on = action_log.read_text(encoding="utf-8")
    check(
        "T5: read-only tools logged with duration_ms when log_read_only_tools=True",
        "ro:get_system_info ::" in log_on and "status=ok" in log_on and "duration_ms=" in log_on,
        log_on.strip(),
    )


def main() -> int:
    prod_before = snapshot_production_state(ROOT)
    try:
        with isolated_agent_sandbox() as env:
            asyncio.run(test_t1_nonblocking_and_caps(env))
            test_t2_loopback_proxy_bypass()
            test_t3_shared_cloudflared_guard()
            test_t4_powershell_temp_script_and_pythonioencoding(env)
            asyncio.run(test_t5_issue20_enhancements(env))
    finally:
        clean, diffs = verify_zero_production_delta(ROOT, prod_before)
        check("T0: zero production delta after test suite", clean, ", ".join(diffs))

    print(f"\nIssue Batch Fixes (#17/#18/#20/#21) summary: FAILS={FAILS}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())

r"""Isolated regression suite for M-INV (INC-008) — Restart Resilience, HTTP Observability & Wedged Recovery.

Covers:
  R1 - StatelessGetGuardMiddleware (GET /mcp -> 405 in stateless_http=True, 401 before 405 when auth enabled, POST /mcp succeeds with stale sid)
  R2 - MCPRequestObservabilityMiddleware (timestamped [http] logs, /<redacted> token masking, no raw token/sid leakage, healthy GET /health noise suppression)
  R3 - Graceful sentinel shutdown (run_with_graceful_sentinel ignores wrong PID, triggers uvicorn should_exit on matching PID, cleans sentinel & server.pid)
  R4 - Startup script invariants (start.sh pure LF, stop_processes without --teardown vs stop_all --stop teardown, start.ps1 preflight before stop + Stop-ProcessesGracefully)
  R5 - Watchdog HTTP /health probe + evaluate_server_health (startup grace, consecutive failure threshold, recovery reset)
  R6 - Admin restart_mcp control endpoint & README restart guidance sync

Run safely isolated:
    .\.venv\Scripts\python.exe -u tests/test_restart_resilience.py
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import httpx
import uvicorn
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin
import server as mcp_server
import watchdog
from tests._isolated_harness import (
    isolated_agent_sandbox,
    snapshot_production_state,
    verify_zero_production_delta,
)

FAILS = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global FAILS
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" ({detail})" if detail else ""))
    if not cond:
        FAILS += 1


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def test_r1_r2_asgi(env: dict) -> None:
    fake_tok = env["fake_mcp_token"]
    http_logs: list[str] = []

    with (
        mock.patch.object(mcp_server, "MCP_TOKEN", fake_tok),
        mock.patch.object(mcp_server, "STATELESS_HTTP", True),
        mock.patch.object(mcp_server.mcp, "_session_manager", None),
    ):
        base_app = mcp_server.build_app(auth_mode_override="token")
        inner = mcp_server.mcp.streamable_http_app()
        if isinstance(base_app, mcp_server.MCPRequestObservabilityMiddleware):
            base_app._log_fn = http_logs.append

        async with inner.router.lifespan_context(inner):
            transport = httpx.ASGITransport(app=base_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                # 1. Unauthenticated GET /mcp MUST return 401 (BearerTokenMiddleware runs before StatelessGetGuardMiddleware)
                r_unauth = await client.get("/mcp", headers={"Accept": "text/event-stream"})
                check("R1: unauthenticated GET /mcp returns 401", r_unauth.status_code == 401, f"got {r_unauth.status_code}")

                # 2. Authenticated GET /mcp MUST return 405 with Allow: POST
                r_get = await client.get(
                    f"/{fake_tok}/mcp",
                    headers={"Accept": "text/event-stream"},
                )
                check(
                    "R1: authenticated GET /mcp returns 405 Allow: POST",
                    r_get.status_code == 405 and r_get.headers.get("allow") == "POST",
                    f"status={r_get.status_code} allow={r_get.headers.get('allow')}",
                )

                # 3. Authenticated POST /mcp initialize + stale mcp-session-id tools/list -> 200 OK
                post_headers = {
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                }
                r_init = await client.post(
                    f"/{fake_tok}/mcp",
                    headers=post_headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {"name": "r1-test", "version": "1.0"},
                        },
                    },
                )
                check("R1: authenticated POST /mcp initialize returns 200", r_init.status_code == 200)

                stale_sid = "SECRET_STALE_SESSION_XYZ_987"
                r_list = await client.post(
                    f"/mcp?token={fake_tok}",
                    headers={**post_headers, "mcp-session-id": stale_sid, "mcp-protocol-version": "2025-03-26"},
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                )
                check(
                    "R1: POST /mcp with stale mcp-session-id returns 200 in stateless mode",
                    r_list.status_code == 200 and '"tools"' in r_list.text,
                    f"status={r_list.status_code}",
                )

                # 4. Healthy GET /health returns 200 and is NOT logged by observability middleware
                before_health_len = len(http_logs)
                r_health = await client.get("/health")
                check("R1/R2: GET /health returns 200", r_health.status_code == 200)
                check(
                    "R2: healthy GET /health does not spam observability log",
                    len(http_logs) == before_health_len,
                    f"delta={len(http_logs) - before_health_len}",
                )

    joined_logs = "\n".join(http_logs)
    check(
        "R2: observability logs include [http], redacted token path, status codes & sid presence",
        "[http]" in joined_logs
        and "/<redacted>/mcp -> 405" in joined_logs
        and "/<redacted>/mcp -> 200" in joined_logs
        and "sid=present" in joined_logs
        and "proto=2025-03-26" in joined_logs,
        joined_logs,
    )
    check(
        "R2: observability logs NEVER contain raw MCP token or raw session id",
        fake_tok not in joined_logs and stale_sid not in joined_logs,
    )


def test_r3_graceful_sentinel(env: dict) -> None:
    rt_logs = env["runtime"] / "logs"
    rt_logs.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    test_pid = 999901

    with (
        mock.patch.object(mcp_server, "MCP_TOKEN", ""),
        mock.patch.object(mcp_server, "STATELESS_HTTP", True),
        mock.patch.object(mcp_server.mcp, "_session_manager", None),
    ):
        app = mcp_server.build_app()
        uv_cfg = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=2,
        )
        uv_srv = uvicorn.Server(uv_cfg)
        events: list[str] = []

        t = threading.Thread(
            target=mcp_server.run_with_graceful_sentinel,
            args=(uv_srv,),
            kwargs={"logs_dir": rt_logs, "poll_interval": 0.05, "pid": test_pid, "log_fn": events.append},
            daemon=True,
        )
        t.start()

        # Wait for server to listen
        ready = False
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if watchdog.http_health_alive(port, timeout=1.0):
                ready = True
                break
            time.sleep(0.1)
        check("R3: isolated uvicorn server started on ephemeral port", ready, f"port={port}")

        # Wrong PID sentinel MUST NOT shut down our server
        wrong_sentinel = mcp_server.graceful_stop_sentinel_path(pid=test_pid + 1, logs_dir=rt_logs)
        wrong_sentinel.write_text("", encoding="utf-8")
        time.sleep(0.2)
        check("R3: wrong-PID sentinel leaves server alive", not uv_srv.should_exit and watchdog.http_health_alive(port, timeout=1.0))
        wrong_sentinel.unlink(missing_ok=True)

        # Pid file created during run
        pid_file = rt_logs / "server.pid"
        check("R3: server.pid records active PID during run", pid_file.is_file() and pid_file.read_text(encoding="utf-8").strip() == str(test_pid))

        # Matching PID sentinel shuts uvicorn down cleanly
        right_sentinel = mcp_server.graceful_stop_sentinel_path(pid=test_pid, logs_dir=rt_logs)
        right_sentinel.write_text("", encoding="utf-8")
        t.join(timeout=8.0)
        check("R3: matching PID sentinel triggers clean exit", not t.is_alive() and bool(uv_srv.should_exit))
        check("R3: sentinel & server.pid cleaned up on exit", not right_sentinel.exists() and not pid_file.exists())
        check(
            "R3: graceful shutdown emits lifecycle log",
            any("[lifecycle] graceful shutdown requested via sentinel" in e for e in events),
            str(events),
        )


def test_r4_scripts_invariants() -> None:
    sh_path = ROOT / "start.sh"
    sh_bytes = sh_path.read_bytes()
    sh_text = sh_bytes.decode("utf-8")
    check("R4: start.sh uses pure LF line endings", b"\r" not in sh_bytes)

    stop_proc_start = sh_text.index("stop_processes() {")
    stop_all_start = sh_text.index("stop_all() {")
    stop_proc_body = sh_text[stop_proc_start:stop_all_start]
    stop_all_body = sh_text[stop_all_start : sh_text.index("probe_http() {")]

    check(
        "R4: start.sh stop_processes does NOT run tailscale teardown",
        "tailscale_manager.py" not in stop_proc_body and "--teardown" not in stop_proc_body,
    )
    check(
        "R4: start.sh stop_all runs tailscale_manager.py --teardown (only for --stop)",
        "--teardown" in stop_all_body and 'if [[ "$ACTION" == "stop" ]]; then\n  stop_all' in sh_text,
    )
    check(
        "R4: start.sh restart runs tailscale --apply BEFORE stop_processes",
        sh_text.index("tailscale_manager.py\" \"${APPLY_ARGS[@]}") < sh_text.rindex("stop_processes"),
    )

    ps1_text = (ROOT / "start.ps1").read_text(encoding="utf-8")
    check(
        "R4: start.ps1 defines Stop-ProcessesGracefully and never calls tailscale reset",
        "function Stop-ProcessesGracefully" in ps1_text and "funnel reset" not in ps1_text and "serve reset" not in ps1_text,
    )
    check(
        "R4: start.ps1 runs --apply preflight BEFORE Stop-ProcessesGracefully in START mode",
        ps1_text.index('"--apply"') < ps1_text.rindex("Stop-ProcessesGracefully -IncludeTunnel"),
    )
    check(
        "R4: start.ps1 skips redundant 2s sleep when tailscale_manager reports already_configured",
        "already_configured" in ps1_text and "if (-not $alreadyConfigured)" in ps1_text,
    )


def test_r5_watchdog_health() -> None:
    port = _free_port()

    class _HealthHandler(BaseHTTPRequestHandler):
        status_to_send = 200
        body_to_send = b'{"status":"ok"}'

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                self.send_response(self.status_to_send)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(self.body_to_send)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), _HealthHandler)
    thr = threading.Thread(target=srv.serve_forever, daemon=True)
    thr.start()
    try:
        check("R5: http_health_alive returns True on 200 ok", watchdog.http_health_alive(port, timeout=2.0))
        _HealthHandler.status_to_send = 500
        _HealthHandler.body_to_send = b'{"status":"error"}'
        check("R5: http_health_alive returns False on 500", not watchdog.http_health_alive(port, timeout=2.0))
    finally:
        srv.shutdown()
        srv.server_close()

    check("R5: http_health_alive returns False on closed port", not watchdog.http_health_alive(port, timeout=1.0))

    # Startup grace suppresses false restarts immediately after spawn
    streak, restart, reason = watchdog.evaluate_server_health(False, started_at=100.0, now=110.0, unhealthy_streak=4)
    check("R5: startup grace period resets streak and suppresses restart", streak == 0 and not restart and reason == "startup_grace")

    # Consecutive failures escalate until threshold, then healthy probe resets streak
    streak = 0
    for step in range(1, 6):
        streak, restart, reason = watchdog.evaluate_server_health(False, started_at=100.0, now=130.0 + step, unhealthy_streak=streak)
        if step < 6:
            assert not restart
    check("R5: streak 5 does not trigger early restart", streak == 5 and not restart)
    streak, restart, reason = watchdog.evaluate_server_health(False, started_at=100.0, now=140.0, unhealthy_streak=streak)
    check("R5: streak 6 triggers wedged_threshold_reached restart", streak == 6 and restart and reason == "wedged_threshold_reached")
    streak, restart, reason = watchdog.evaluate_server_health(True, started_at=100.0, now=145.0, unhealthy_streak=streak)
    check("R5: healthy probe resets streak to 0", streak == 0 and not restart and reason == "ok")


def test_r6_admin_and_readme(env: dict) -> None:
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    check(
        "R6: README avoids overclaiming automatic Gemini session survival across restarts and documents restart_mcp",
        "without dropping your Gemini session" not in readme_text and "INC-008" in readme_text and "restart_mcp" in readme_text,
    )

    adm_tok = env["fake_admin_token"]
    app = admin.build_app()
    client = TestClient(app)

    # Login to obtain session cookie + CSRF token
    r_login = client.post("/api/login", json={"token": adm_tok})
    check("R6: Admin sandbox login succeeds", r_login.status_code == 200, r_login.text)
    csrf = r_login.json().get("csrf_token", "")

    # 1. With no server PID running, restart_mcp returns 409 cleanly
    r_none = client.post("/api/control/restart_mcp", headers={"X-CSRF-Token": csrf})
    check("R6: POST /api/control/restart_mcp returns 409 when no live server PID", r_none.status_code == 409, r_none.text)

    # 2. With a mocked alive PID in logs/watchdog-state.json, restart_mcp dispatches graceful_stop_process
    rt_logs = env["runtime"] / "logs"
    rt_logs.mkdir(parents=True, exist_ok=True)
    (rt_logs / "watchdog-state.json").write_text(json.dumps({"server_pid": 43210}), encoding="utf-8")

    dispatched: list[int] = []
    done_ev = threading.Event()

    def _fake_graceful_stop(pid: int, **_kw):
        dispatched.append(int(pid))
        done_ev.set()

    with (
        mock.patch.object(admin.pos, "pid_exists", side_effect=lambda p: int(p) == 43210),
        mock.patch.object(admin.watchdog, "graceful_stop_process", side_effect=_fake_graceful_stop),
    ):
        r_ok = client.post("/api/control/restart_mcp", headers={"X-CSRF-Token": csrf})
        done_ev.wait(timeout=2.0)

    check(
        "R6: POST /api/control/restart_mcp returns 200 and dispatches graceful_stop_process",
        r_ok.status_code == 200 and r_ok.json().get("action") == "restart_mcp" and dispatched == [43210],
        f"status={r_ok.status_code} dispatched={dispatched}",
    )


def test_r7_watchdog_lock_and_backoff(env: dict) -> None:
    lock_p = env["runtime"] / "logs" / "watchdog.lock"
    handle, holder = watchdog.acquire_watchdog_lock(lock_p)
    check("R7: acquire_watchdog_lock acquires free lock", handle is not None and holder is None)
    try:
        probe_code = (
            "import json, sys; from pathlib import Path; "
            f"sys.path.insert(0, {str(ROOT)!r}); "
            "import watchdog; "
            f"h, p = watchdog.acquire_watchdog_lock(Path({str(lock_p)!r})); "
            "print(json.dumps({'acquired': h is not None, 'holder': p})); "
            "watchdog.release_watchdog_lock(h)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe_code],
            capture_output=True,
            text=True,
            timeout=10,
        )
        data = json.loads((proc.stdout or "{}").strip().splitlines()[-1]) if proc.stdout.strip() else {}
        check(
            "R7: competing subprocess cannot acquire active watchdog lock and sees holder PID",
            proc.returncode == 0 and data.get("acquired") is False and data.get("holder") == os.getpid(),
            f"rc={proc.returncode} data={data} expected_pid={os.getpid()} stderr={proc.stderr.strip()}",
        )
    finally:
        watchdog.release_watchdog_lock(handle)

    handle2, holder2 = watchdog.acquire_watchdog_lock(lock_p)
    check("R7: lock can be re-acquired cleanly after release", handle2 is not None and holder2 is None)
    watchdog.release_watchdog_lock(handle2)

    check("R7: compute_crash_backoff returns 0 for streak <= 1", watchdog.compute_crash_backoff(0) == 0.0 and watchdog.compute_crash_backoff(1) == 0.0)
    b2 = watchdog.compute_crash_backoff(2)
    b3 = watchdog.compute_crash_backoff(3)
    b4 = watchdog.compute_crash_backoff(4)
    b8 = watchdog.compute_crash_backoff(8)
    check(
        "R7: compute_crash_backoff scales exponentially and caps at 30s",
        0.0 < b2 < b3 < b4 <= b8 <= 30.0 and b8 == 30.0,
        f"b2={b2} b3={b3} b4={b4} b8={b8}",
    )


def test_r8_systemd_control_routing(env: dict) -> None:
    pos_mod = admin.pos
    check(
        "R8: should_use_systemd_user_control True when in unit cgroup",
        pos_mod.should_use_systemd_user_control(
            "restart",
            info={"available": True, "unit_exists": True, "loaded": True, "active": False, "in_unit_cgroup": True},
        )[0]
        is True,
    )
    check(
        "R8: should_use_systemd_user_control True when unit active",
        pos_mod.should_use_systemd_user_control(
            "restart",
            info={"available": True, "unit_exists": True, "loaded": True, "active": True, "in_unit_cgroup": False},
        )[0]
        is True,
    )
    check(
        "R8: should_use_systemd_user_control False for manual/inactive session",
        pos_mod.should_use_systemd_user_control(
            "restart",
            info={"available": True, "unit_exists": True, "loaded": True, "active": False, "in_unit_cgroup": False},
        )[0]
        is False,
    )
    check(
        "R8: should_use_systemd_user_control False when systemd unavailable",
        pos_mod.should_use_systemd_user_control(
            "restart",
            info={"available": False, "unit_exists": True, "loaded": False, "active": False, "in_unit_cgroup": True},
        )[0]
        is False,
    )

    adm_tok = env["fake_admin_token"]
    client = TestClient(admin.build_app())
    r_login = client.post("/api/login", json={"token": adm_tok})
    csrf = r_login.json().get("csrf_token", "")
    headers = {"X-CSRF-Token": csrf}

    # Case 1: Systemd-owned -> dispatches run_linux_systemd_control, never Popen(start.sh)
    sd_called: list[str] = []
    sd_done = threading.Event()

    def _fake_sd_run(action: str, *_a, **_kw):
        sd_called.append(action)
        sd_done.set()
        return True, ""

    with (
        mock.patch.object(admin.pos, "IS_WINDOWS", False),
        mock.patch.object(
            admin.pos,
            "linux_systemd_service_info",
            return_value={"available": True, "unit_exists": True, "loaded": True, "active": True, "in_unit_cgroup": True},
        ),
        mock.patch.object(admin.pos, "run_linux_systemd_control", side_effect=_fake_sd_run),
        mock.patch.object(admin.subprocess, "Popen") as popen_mock,
    ):
        r1 = client.post("/api/control/restart", headers=headers)
        sd_done.wait(timeout=2.0)
        check(
            "R8: systemd-owned restart returns 200 systemd_user without spawning start.sh",
            r1.status_code == 200 and r1.json().get("backend") == "systemd_user" and sd_called == ["restart"] and popen_mock.call_count == 0,
            f"status={r1.status_code} body={r1.text} called={sd_called} popen={popen_mock.call_count}",
        )

    # Case 2: Inside systemd cgroup but user bus unavailable -> 503, never Popen(start.sh)
    with (
        mock.patch.object(admin.pos, "IS_WINDOWS", False),
        mock.patch.object(
            admin.pos,
            "linux_systemd_service_info",
            return_value={"available": False, "unit_exists": True, "loaded": False, "active": False, "in_unit_cgroup": True},
        ),
        mock.patch.object(admin.subprocess, "Popen") as popen_mock,
    ):
        r2 = client.post("/api/control/restart", headers=headers)
        check(
            "R8: systemd cgroup with unavailable bus returns 503 without spawning start.sh",
            r2.status_code == 503 and r2.json().get("error") == "systemd_bus_unavailable" and popen_mock.call_count == 0,
            f"status={r2.status_code} body={r2.text} popen={popen_mock.call_count}",
        )

    # Case 3: Non-systemd manual session -> falls back to start.sh
    with (
        mock.patch.object(admin.pos, "IS_WINDOWS", False),
        mock.patch.object(
            admin.pos,
            "linux_systemd_service_info",
            return_value={"available": True, "unit_exists": True, "loaded": True, "active": False, "in_unit_cgroup": False},
        ),
        mock.patch.object(admin.subprocess, "Popen") as popen_mock,
    ):
        r3 = client.post("/api/control/restart", headers=headers)
        check(
            "R8: manual non-systemd session delegates restart to start.sh",
            r3.status_code == 200 and popen_mock.call_count == 1,
            f"status={r3.status_code} body={r3.text} popen={popen_mock.call_count}",
        )

    sh_text = (ROOT / "start.sh").read_text(encoding="utf-8")
    check(
        "R8: start.sh coordinates with systemd --user",
        "stop_systemd_service_if_active" in sh_text and "systemctl --user" in sh_text,
    )


def test_r9_dashboard_restart_mcp_ui() -> None:
    html_text = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    check(
        "R9: web/index.html exposes Restart MCP control button",
        'data-ctrl="restart_mcp"' in html_text and 'data-i18n="btn_restart_mcp"' in html_text,
    )
    i18n_text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    cnt = i18n_text.count("btn_restart_mcp:")
    check("R9: web/i18n.js defines btn_restart_mcp in all 5 locales", cnt >= 5, f"count={cnt}")


def main() -> int:
    prod_before = snapshot_production_state(ROOT)
    try:
        with isolated_agent_sandbox() as env:
            asyncio.run(test_r1_r2_asgi(env))
            test_r3_graceful_sentinel(env)
            test_r4_scripts_invariants()
            test_r5_watchdog_health()
            test_r6_admin_and_readme(env)
            test_r7_watchdog_lock_and_backoff(env)
            test_r8_systemd_control_routing(env)
            test_r9_dashboard_restart_mcp_ui()
    finally:
        clean, diffs = verify_zero_production_delta(ROOT, prod_before)
        check("R0: zero production delta after test suite", clean, ", ".join(diffs))

    print(f"\nRestart Resilience (M-INV) summary: FAILS={FAILS}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())

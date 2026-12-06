# Changelog — Gemini PC Agent

## [Unreleased] — Security Hardening (M0) + Tailscale Port Isolation (M1) + Process Supervisor (M2) (branch `phase1-security-hardening`)

### Process Supervisor & Non-Blocking Execution (`M2` / `INC-002`, `INC-003`, `INC-006`)
- New `process_supervisor.py`: cross-platform async `ProcessSupervisor` with
  dedicated asyncio daemon loop, Windows Job Objects (`KILL_ON_JOB_CLOSE`) +
  `taskkill` fallback, POSIX process-group `SIGTERM`→`SIGKILL` escalation,
  concurrent stdout/stderr draining, byte-capped per-job logs, seek-based
  `tail_log_file()`, 6 standardized job states (`queued`, `running`, `succeeded`,
  `failed`, `timed_out`, `cancelled`), semaphore concurrency cap, and startup
  orphan PID reconciliation.
- `server.py`: converted `run_command` to non-blocking `async` execution with
  configurable `server.sync_command_soft_timeout` (default `12`s) returning a
  tracked `job_id` and partial output while long commands finish in background.
- `tools/jobs.py`, `watchdog.py`, `web/app.js`: unified background jobs and
  scheduled/manual tasks through `process_supervisor.get_supervisor()`, removed
  duplicate shadowed `_exec_scheduled_task`, and enabled Stop for `queued` jobs.
- `platform_os.py`: added `PATHEXT` and non-secret OS runtime variables to
  `_SAFE_ENV_VARS` so PowerShell subprocesses resolve native executables cleanly
  under isolated environments.
- Added `tests/test_process_supervisor.py` (`23/23 PASS`) and wired into
  `.github/workflows/ci.yml`.

### Tailscale Port Isolation (`M1` / `INC-001`)
- New `tailscale_manager.py`: fixture-tested Serve/Funnel JSON status parser,
  exact port/backend/exposure ownership verification, pre-flight conflict
  detection across `443`/`8443`/`10000`, protected foreign private Serve
  safeguard, non-destructive `--https=<port>` apply & ownership-scoped teardown
  (never emits `reset`), and accurate `public-url.txt` formatting.
- `config.py` / `config.example.json`: added validated `tunnel.https_port`
  (default `443`; allowed `443`, `8443`, `10000`) and `tunnel.force_overwrite`
  (default `false`).
- `watchdog.py`, `start.ps1`, `start.sh`: integrated `tailscale_manager.py` for
  pre-flight conflict abort, conflict retry backoff, ownership-verified teardown,
  and accurate port-aware public URL output.
- `admin.py`, `web/index.html`, `web/app.js`: added read-only `GET /api/tunnel/status`,
  HTTPS port selector, explicit `force_overwrite` confirmation dialog, and live
  Tailscale port status display in Settings.
- Added `tests/test_tailscale_isolation.py` (`43/43 PASS`) and wired into
  `.github/workflows/ci.yml`.

### Security fixes

**Path containment (symlink / junction / ADS)**
- `security.py`: symlink/junction/ADS escape detection is now performed on the
  raw/unresolved path **before** `Path.resolve()` can destroy symlink
  information. Every path component is inspected with `lstat`, catching nested
  reparse points and broken/unreachable symlinks (fail closed).
- Reachable symlink/junction targets are validated against
  `access_scope.allowed_projects`; with no allowed projects configured, every
  symlink/junction/ADS is blocked.
- Retains bidirectional containment, Windows junction detection, and Alternate
  Data Stream (ADS) detection.

**DNS rebinding TOCTOU closure (egress proxy)**
- New `tools/egress_proxy.py`: local in-process egress proxy with connection-time
  DNS validation, IP pinning, HTTP absolute-form forwarding, HTTPS CONNECT
  (TLS passthrough, no interception), WebSocket (`ws`/`wss`) support, and a
  fail-closed lifecycle (proxy down ⇒ no direct-network fallback).
- `tools/browser.py`: Chromium is launched through the proxy (`proxy=`); Node
  HTTP stack preflight fetches are routed through the proxy via
  `_fetch_via_proxy()`. Loopback self-access (Dashboard `127.0.0.1:8768`, MCP
  health `127.0.0.1:8767`) stays direct and is guarded by the exact-origin
  allowlist + auth gate.
- `validate_destination()` accepts an injectable resolver for controlled
  rebinding simulation in tests.

### Tests added

- `tests/test_symlink_junction_containment.py`: SYM-001..SYM-012 (normal path,
  symlink to outside, broken symlink, nested symlink, Windows junction, ADS,
  symlink loop, non-existent safe target).
- `tests/test_dns_rebinding.py`: DNS-001..DNS-022 (injectable-resolver policy
  tests + real-proxy end-to-end tests: public allowed, private/rebinding
  blocked, proxy-unavailable fail-closed, loopback self-access).

### Test fixtures

- `tests/test_phase0_security.py`: AC6 vault fixture is now portable — it probes
  candidate vault roots (user home, repository root, system temp) through
  `security.check_path_access()` instead of hardcoding a Windows path. Passes on
  Windows (AppData and non-AppData checkouts) and Linux.

### CI (`.github/workflows/ci.yml`)

- Compile step now includes the new security test files.
- New CI steps: symlink/junction containment tests and DNS rebinding/egress proxy
  tests, run on both `ubuntu-latest` and `windows-latest`.
- Browser SSRF regression suite now runs cross-platform (was Windows-only;
  verified green on Linux via the egress proxy).

### Verification

- Windows: Phase 0 122/0, Phase 8 FAILS=0, Browser SSRF exit 0, SYM 14/0,
  DNS 27/0 — all from a clean `git archive HEAD` snapshot.
- Linux (via SSH, clean snapshot, isolated venv): Phase 0 122/0, Phase 8
  FAILS=0, Browser SSRF exit 0, SYM 14/0, DNS 27/0.
- Production files, services, firewall, ports 8767/8768 untouched. No push,
  merge, tag, or release performed.

### Known limitations

- Chromium bypasses its own proxy for loopback; self-access remains protected by
  the exact-origin allowlist (not widened).
- Proxy is a single local listener (`127.0.0.1`) managed alongside the browser
  lifecycle; it is not exposed publicly.

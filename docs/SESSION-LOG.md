# Session Log — Gemini PC Agent

## 2026-12-06 — AIDF Consolidation, Defect Remediation & M0 Verification
- **Focus:** Audit all four divergent Git worktrees, eliminate naming collisions via AIDF milestones (`M0`–`M6`), independently verify all Phase 0 / Wave 2 security hardening tests, and consolidate onto `D:\jalal\Gemini-PC-Agent-wt-phase1` (`phase1-security-hardening`).
- **Defects Caught & Fixed During Independent Verification:**
  1. `admin.py`: Removed two orphaned `except Exception as exc:` + `return JSONResponse({"ok": True, "job": meta, ...})` blocks in `api_templates_run()` (lines 1062–1064) and `api_commands_rerun()` (lines 1448–1450) that caused `py_compile` to fail with `SyntaxError`.
  2. `tools/browser.py`: Fixed 13/38 failures in `tests/test_browser_ssrf_runtime.py` caused by allowlisted literal loopback (`127.0.0.1`, `[::1]`) traffic being routed through `EgressProxy` (which strictly rejects loopback) and uppercase HTTP header keys (`Location` vs `location`) + partial body reads in `_fetch_via_proxy()`. Added `bypass="127.0.0.1,[::1]"` to Chromium launch proxy config, allowed pre-approved exact-origin literal loopback direct sockets in `_fetch_via_proxy()`, lowercased response header keys, and bounded body reads up to EOF/2 MiB while keeping `tools/egress_proxy.py` strictly fail-closed on all non-approved/hostname destinations.
- **Decisions Recorded:** `ADR-001` (translated/moved into `docs/DECISION-LOG.md`), `ADR-002` (AIDF Milestone Re-Alignment, Worktree Consolidation & Option B branch hold).
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `py_compile` across 35 files: `35/35 PASS` (`exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `pytest tests/test_browser_ssrf_runtime.py -v`: `38 passed in 38.18s` (`BROWSER_SUITE_ASSERTIONS=105`, `exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - *Scope note:* Linux runtime was not re-tested after the `admin.py` and `tools/browser.py` fixes during this Windows session.
- **Documentation & Cleanup:**
  - Deleted non-English root artifacts `ADR-001-local-egress-proxy.md` and `PHASE1-SECURITY-HARDENING-REPORT.md`.
  - Created 6 AIDF continuity documents in `docs/` and synchronized `IMPROVEMENT_PLAN.md`, `INCIDENT_LOG.md`, `IMPLEMENTATION_INVENTORY.md`, and `SECURITY.md`.
  - Removed redundant worktrees (`wt-docs-phase0`, `wt-phase0`) and branches (`phase0-doc-baseline`, `phase0-security-hardening`).
- **Handoff Notes:** `main` (`D:\jalal\Gemini-PC-Agent`, `v1.4.1`) remains untouched. Next active work starts cleanly at **`M1` (`T-006` — Tailscale Port Isolation, `INC-001`)** inside `D:\jalal\Gemini-PC-Agent-wt-phase1`.

## 2026-12-06 — Session 2: Milestone M1 Implementation & Verification (Tailscale Port Isolation)
- **Focus:** Implement and isolate `M1` (`INC-001`, `T-006`–`T-008`) across `tailscale_manager.py`, configuration schema, Watchdog, Windows/Linux startup scripts, and Admin Dashboard Settings UI/API.
- **Completed & Verified:**
  - Created `tailscale_manager.py` with `ALLOWED_HTTPS_PORTS = (443, 8443, 10000)`, fixture-tested `parse_tailscale_serve_json()`, `is_agent_owned_mapping()`, `inspect_tailscale_ports()`, `build_spawn_cmd()`, `build_teardown_cmds()`, `safe_apply_tunnel()`, `safe_teardown_tunnel()`, `format_public_url()`, and CLI flags (`--inspect`, `--apply`, `--teardown`, `--public-url`).
  - Wired `tunnel.https_port` (`443` default, validated `443`/`8443`/`10000`) and `tunnel.force_overwrite` (`False` default) into `config.py`, `config.example.json`, `watchdog.py`, `start.ps1`, `start.sh`, `admin.py` (`GET /api/tunnel/status`, `RESTART_REQUIRED_PATHS`, `api_status`, `api_control_emergency` dry-run), `web/index.html`, and `web/app.js`.
  - Created isolated suite `tests/test_tailscale_isolation.py` and wired it into `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `start.ps1` PowerShell AST parse check: `0` parse errors
  - `py_compile` (37 files): `37/37 PASS` (`exit 0`)
  - `tests/test_tailscale_isolation.py`: `43/43 PASS` (`exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - *Scope note:* Linux runtime (`start.sh` + Linux Tailscale CLI) was not executed in this Windows session and awaits CI / Linux test.
- **Handoff Notes:** `M1` is complete and verified on `phase1-security-hardening`. Ready for user decision: continue to **`M2` (Process Supervisor)** or merge/release **`M0 + M1`** (`T-005`).

## 2026-12-06 — Session 3: Milestone M2 Implementation & Verification (Process Supervisor)
- **Focus:** Implement and verify `M2` (`INC-002`, `INC-003`, `INC-006`, `T-009`–`T-012`) using one shared async Process Supervisor subsystem.
- **Defects Caught & Fixed During M2 Verification:**
  1. `process_supervisor.py`: `_ManagedJob.lock` used a non-reentrant `threading.Lock()`, causing self-deadlock when `_run_managed_job()` and `snapshot_dict()` called `meta_dict()` while holding the lock. Fixed with `threading.RLock()` and `_meta_dict_unlocked()`, keeping `notify_done()` outside lock scope.
  2. `platform_os.py`: `filter_subprocess_env()` omitted `PATHEXT` (and standard non-secret Windows OS vars like `COMSPEC`, `SYSTEMDRIVE`, `OS`, `PROGRAMFILES`), causing PowerShell subprocesses on Windows to silently skip native `.exe` invocations (e.g., `.venv\Scripts\python.exe`). Added safe non-secret OS runtime keys to `_SAFE_ENV_VARS`.
- **Completed & Verified:**
  - Created `process_supervisor.py` with Windows Job Objects (`KILL_ON_JOB_CLOSE`), POSIX process-group `SIGTERM`→`SIGKILL` escalation, concurrent pipe draining with incremental UTF-8 decoder & bounded log cap, seek-based `tail_log_file()`, 6 standardized job states, semaphore concurrency caps, and startup `reconcile_orphans()`.
  - Updated `config.py` / `config.example.json` (`sync_command_soft_timeout=12`, `max_concurrent_jobs=8`, `max_job_log_bytes=5242880`), converted `server.run_command` to `async` soft-timeout handoff, routed `tools/jobs.py` and `watchdog.execute_task_with_security` through `process_supervisor`, removed duplicate dead `_exec_scheduled_task` in `watchdog.py`, and updated `web/app.js` to show Stop for `queued` jobs.
  - Created isolated suite `tests/test_process_supervisor.py` (`23/23 PASS`) and wired into `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `py_compile` (39 files): `39/39 PASS` (`exit 0`)
  - `tests/test_process_supervisor.py`: `23/23 PASS` (`exit 0`)
  - `tests/test_tailscale_isolation.py`: `43/43 PASS` (`exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - *Scope note:* Linux runtime execution has not been re-run in this Windows session.
- **Handoff Notes:** `M2` is complete and verified on `phase1-security-hardening`. Ready for user decision: proceed to **`M3` (Gemini Web File-Writing Compatibility)** or merge/release **`M0 + M1 + M2`** (`T-005`).

## 2026-12-06 — Session 4: Milestone M3 Implementation & Verification (Gemini Web File-Writing Compatibility)
- **Focus:** Implement and verify `M3` (`INC-004`, `T-013`–`T-014`) with a shared atomic file I/O subsystem and strict non-secret local template substitution.
- **Completed & Verified:**
  - Created `file_io.py` providing cross-platform atomic writes (`tempfile.mkstemp` + `fsync` + `os.replace` with retry & orphan `.tmp` cleanup), validated text encodings (disallowing Base64/hex/rot13/zlib obfuscation codecs), `server.max_write_bytes` enforcement (default 10 MiB, clamped 64 KiB–50 MiB), CRLF/LF-preserving reads, binary NUL-byte rejection, and single-pass `render_template_strict()` over approved built-in URLs/ports, sanitized `GPA_PUBLIC_BASE_URL` origin, and validated non-secret `features.template_placeholders` (`GPA_CUSTOM_*`).
  - Added `write_template_file` (62nd built-in tool) in `tools/files_ext.py` and wired it through `tool_registry.py`, `security.py` (`_FILE_AND_GIT_TOOLS`, approval previews, atomic Undo restore), and `server.py` (`check_path_access`, `snapshot_for_undo`) without echoing resolved local URLs or tokens in MCP outputs or `actions.log`.
  - Standardized atomic writes onto `file_io` across `server.py` (`write_file`), `tools/files_ext.py` (`edit_file` with CRLF preservation and binary guard), `tools/obsidian.py`, `tools/productivity.py`, `agent_brain.py`, and `security.py` (`restore_undo`).
  - Created isolated suite `tests/test_file_writing_compat.py` (T1–T10, zero production delta), updated built-in tool count assertions (`61` → `62`) in `tests/test_phase0_security.py` and `tests/test_phase8_context.py`, and wired `file_io.py` + `tests/test_file_writing_compat.py` into `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `py_compile` (43 files): `43/43 PASS` (`exit 0`)
  - `tests/test_file_writing_compat.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - `tests/test_tailscale_isolation.py`: `43/43 PASS` (`exit 0`)
  - `tests/test_process_supervisor.py`: `23/23 PASS` (`exit 0`)
  - `pytest tests/test_browser_ssrf_runtime.py -v`: `38 passed in 37.94s` (`exit 0`)
  - *Scope note:* Linux runtime execution (POSIX permission preservation, Linux CI scripts) has not been executed in this Windows session.
- **Handoff Notes:** `M3` is complete and verified on `phase1-security-hardening`. Ready for user decision: proceed to **`M4` (Linux Parity & Multi-Node Support)** or merge/release **`M0 + M1 + M2 + M3`** (`T-005`).

## 2026-12-06 — Session 5: Milestone M4 Implementation & Verification (Linux Parity & Multi-Node Support)
- **Focus:** Implement and verify `M4` (`INC-005`, `T-015`–`T-017`) across node identity, central platform capabilities, non-destructive Linux autostart, and Dashboard UI/API parity.
- **Completed & Verified:**
  - Created `capabilities.py` with centralized detection across Windows, Linux X11, Linux Wayland, and Headless sessions (`uia`, `clipboard`, `screenshot`, `mouse_keyboard`, `window_management`, `browser`, `notifications`, `autostart_backend`) plus `build_node_summary()`.
  - Added configurable `server.name` to `config.py` and `config.example.json` (with platform defaults `WindowsPCAgent` / `LinuxPCAgent` via `platform_os.default_server_name()`), tracked in `admin.RESTART_REQUIRED_PATHS`, and wired into `server.py`, `admin.py`, and `tools/context_tools.py`.
  - Enforced identical platform capability gating in `PolicyFastMCP.list_tools()`, `PolicyFastMCP.call_tool()` (`capability_blocked` audit log), `context_tools._build_capability_domains()`, and `admin.api_tools_get()` while retaining all 62 built-in tools on Windows.
  - Hardened Linux autostart: created LF-clean `install-autostart.sh` (`--enable`/`--disable`/`--status`/`--linger`), added `watchdog.py --sync-runtime`, quoted systemd unit directives with `After=network-online.target` (no `tailscaled.service` assumption), ensured disabling never passes `--now` or `stop`, and updated `start.sh --status` to report node name, HTTPS port, and public `/health`.
  - Updated Dashboard (`web/index.html`, `web/i18n.js`, `web/app.js`) to display `#nodeMetaBar` and `#nodeIdentitySub`, remove hardcoded Windows/61/54 strings, handle POSIX `/` mount tabs, add `server.name` in Settings, and show `Unavailable` badges for host-unsupported tools.
  - Created isolated suite `tests/test_linux_parity.py` (`FAILS=0`), updated platform-aware tool count checks in `tests/test_phase0_security.py` and `tests/test_phase8_context.py`, and wired into `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `py_compile` (45 files): `45/45 PASS` (`exit 0`)
  - `tests/test_linux_parity.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - `tests/test_file_writing_compat.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_tailscale_isolation.py`: `43/43 PASS` (`exit 0`)
  - `tests/test_process_supervisor.py`: `23/23 PASS` (`exit 0`)
  - `pytest tests/test_browser_ssrf_runtime.py -v`: `38 passed in 39.72s` (`exit 0`)
  - *Scope note:* Live Linux execution (`bash -n install-autostart.sh`, live `systemd --user`) awaits `ubuntu-latest` CI or Linux host run.
- **Handoff Notes:** `M4` is complete and verified on `phase1-security-hardening`. Ready for user decision: proceed to **`M5` (Self-Diagnostic Mode `--doctor` / `-Doctor`)** or merge/release **`M0`–`M4`** (`T-005`).

## 2026-12-06 — Session 6: Milestone M5 Implementation & Verification (Self-Diagnostic Mode)
- **Focus:** Implement and verify `M5` (`T-018`–`T-019`) adding strictly read-only 6-category diagnostics via `doctor.py`, `start.ps1 -Doctor`, and `start.sh --doctor`.
- **Completed & Verified:**
  - Created `doctor.py` checking `System`, `Processes`, `Networking`, `Security`, `GUI`, and `Endpoints` with `--json` and `--base-dir` CLI options, direct read-only config/jobs/heartbeat parsing (bypassing `cfg.load()` and `process_supervisor.get_supervisor()` to avoid disk writes/threads), read-only `security.check_path_access` verification with `audit_log` suppressed, and in-memory secret scrubbing across all report strings.
  - Wired `-Doctor` / `-Json` into `start.ps1` and `--doctor` / `--json` into `start.sh` before any log directory creation, process shutdown, or Tailscale call.
  - Created isolated suite `tests/test_doctor.py` (`FAILS=0`, D1–D5) verifying 0 disk delta (even on corrupt `config.json` and missing `logs/`), secret non-disclosure, failure/warning detection, script AST/LF integrity, and CLI `--json` execution, and added `doctor.py` + `tests/test_doctor.py` to `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - `start.ps1` AST parse: `0` errors; `start.sh` LF check: zero `\r` bytes
  - `py_compile` (47 files): `47/47 PASS` (`exit 0`)
  - `tests/test_doctor.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_linux_parity.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_platform_os.py`: `PASS` (`Failures: 0`, `exit 0`)
  - `tests/test_file_writing_compat.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_phase0_security.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_symlink_junction_containment.py`: `14/14 PASS` (`exit 0`)
  - `tests/test_dns_rebinding.py`: `27/27 PASS` (`exit 0`)
  - `tests/test_phase8_context.py`: `PASS` (`FAILS=0`, `exit 0`)
  - `tests/test_tailscale_isolation.py`: `43/43 PASS` (`exit 0`)
  - `tests/test_process_supervisor.py`: `23/23 PASS` (`exit 0`)
  - `pytest tests/test_browser_ssrf_runtime.py -v`: `38 passed in 37.93s` (`exit 0`)
  - *Scope note:* Live Linux `./start.sh --doctor` and live POSIX `chmod 600` checks await `ubuntu-latest` CI or Linux host run.
- **Handoff Notes:** `M5` is complete and verified on `phase1-security-hardening`. Ready for user decision: proceed to **`M6` (Automated Testing, Legacy Isolation & Release Hardening)** or merge/release **`M0`–`M5`** (`T-005`).

## 2026-12-06 — Session 7: Milestone M6 Implementation & Verification (Testing Isolation, CI & Release Hardening)
- **Focus:** Implement and verify `M6` (`T-020`–`T-021` DONE; `T-022` ready & gated) by isolating all 9 legacy suites, adding `release_gate.py`, and hardening CI + release workflows.
- **Completed & Verified:**
  - Created `tests/_isolated_harness.py` (`isolated_agent_sandbox`, `snapshot_production_state`, `verify_zero_production_delta`) and refactored all 9 legacy test suites (`test_auth.py`, `test_tools.py`, `test_guardrails.py`, `test_phase3.py`–`test_phase7.py`) to 100% isolated default execution with explicit `--live`/`--live-mutate` opt-in.
  - Created `release_gate.py` and `tests/test_release_gate.py` verifying `config.example.json` schema/invariants, LF shell scripts, Python AST & conflict marker hygiene, SemVer `VERSION == tag`, and `.github/workflows/release.yml` `"$TAG - Gemini Agent"` title policy.
  - Expanded `.github/workflows/ci.yml` (dynamic `*.py`/`tools/*.py`/`tests/*.py` compile, `release_gate.py`, `bash -n *.sh` on Linux, `.ps1` AST on Windows, all 21 test suites) and hardened `.github/workflows/release.yml` (`gate` job before `release` + automatic `--prerelease` for `-rc` tags) plus added `docs/RELEASE-CHECKLIST.md`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - PowerShell AST check (all 6 `*.ps1`): `0` parse errors; all 5 `*.sh` verified pure LF
  - `release_gate.py`: `RELEASE_GATE=PASS` (`exit 0`)
  - `py_compile` (50 files): `50/50 PASS` (`exit 0`)
  - Core & hardening suites (12/12 PASS): `test_release_gate` (`FAILS=0`), `test_doctor` (`FAILS=0`), `test_linux_parity` (`FAILS=0`), `test_platform_os` (`Failures: 0`), `test_file_writing_compat` (`FAILS=0`), `test_tailscale_isolation` (`43/43`), `test_process_supervisor` (`23/23`), `test_phase0_security` (`FAILS=0`), `test_phase8_context` (`FAILS=0`), `test_symlink_junction_containment` (`14/14`), `test_dns_rebinding` (`27/27`), `pytest test_browser_ssrf_runtime.py` (`38 passed`)
  - Isolated legacy suites (9/9 PASS, zero production delta): `test_auth` (`Failures: 0`), `test_tools` (`11/11`), `test_guardrails` (`Failures=0`), `test_phase3` (`Failures=0`), `test_phase4` (`Failures=0`), `test_phase5` (`Failures=0`), `test_phase6a` (`Failures=0`), `test_phase6b` (`Failures=0`), `test_phase7` (`FAILS=0`)
  - *Scope note:* Linux CI execution (`ubuntu-latest` matrix + `release.yml`) awaits GitHub Actions run after merge/push (`G7`).
- **Handoff Notes:** All planned engineering milestones `M0`–`M6` are DONE and verified on `phase1-security-hardening`. Ready for user **`G7` Merge & Release Decision** (`v1.5.0-rc.1` or `v1.5.0`). `M-INV` (`INC-008`) remains `BLOCKED — USER APPROVAL REQUIRED`.

## 2026-12-06 — Session 8: M-INV (INC-008) Investigation & Local Restart-Resilience Hardening
- **Focus:** Execute read-only investigation of `INC-008` (`2026-12-04T13:03:12` Dashboard restart interruption) and implement local Point 1 hardening (`T-023`) on `phase1-security-hardening` without touching live services (`NO MCP RESTART`).
- **Investigation Findings:**
  - Read-only correlation (`actions.log`, `watchdog.log`, `server.err.log`) confirmed ~8–9s hard-kill restart downtime (`Stop-Process -Force`, 0 graceful shutdown messages across 49 restarts), immediate external MCP success, and ~16.5m absence of Gemini Web calls (`H1` upstream connector backoff triggered by abrupt TCP `RST` / `WinError 10054` + funnel/port disruption).
  - In-memory `mcp==1.30.0` `stateless_http=True` ASGI probing falsified `H3` (`POST /mcp` with stale `mcp-session-id` returns `200 OK`), while exposing that `GET /mcp` hung open indefinitely instead of returning `405`.
  - Linux `start.sh` unconditionally ran `--teardown` via `stop_all` during normal restarts, and read-only live observation on `2026-12-06` detected `v1.4.1` PID `6400` wedged (`LISTENING` but `SYN_SENT` on `/health`) while `watchdog.py` only checked `server.poll() is not None`.
- **Completed & Verified:**
  - `server.py`: Added `StatelessGetGuardMiddleware` (`405 Allow: POST` on `GET /mcp` inside `BearerTokenMiddleware`), outermost redacted `MCPRequestObservabilityMiddleware`, and PID-scoped sentinel graceful shutdown (`graceful_stop_sentinel_path` / `run_with_graceful_sentinel` writing `logs/server.pid` to cover Windows `.venv` launcher shims).
  - `start.sh`: Split `stop_processes()` (graceful `TERM` poll before `KILL`, zero teardown) from `stop_all()` (`--stop` only) and moved `--apply` before `stop_processes()` with pure LF preserved.
  - `start.ps1`: Added `Stop-ProcessesGracefully` (stopping watchdog first, triggering sentinel drain on `server.py`, then cleaning survivors) and ran Tailscale/`mcp` preflight checks before stopping running processes (skipping redundant 2s sleep on `already_configured`).
  - `watchdog.py`: Added `http_health_alive()`, `evaluate_server_health()`, and `graceful_stop_process()` with startup grace (`20s`) and threshold (`6` consecutive failed `/health` probes) auto-recovery for wedged servers.
  - `admin.py`: Added `POST /api/control/restart_mcp` (`_resolve_live_server_pid` + async `watchdog.graceful_stop_process`) and documented the restart/backoff nuance in `README.md`, `docs/INCIDENT_LOG.md`, and `docs/TASKS.md`.
  - Created isolated suite `tests/test_restart_resilience.py` (`FAILS=0`) and wired into `.github/workflows/ci.yml`.
- **Verification Evidence (`D:\jalal\Gemini-PC-Agent\.venv\Scripts\python.exe` in `wt-phase1`):**
  - PowerShell AST check (all 6 `*.ps1`): `0` parse errors; all 5 `*.sh` pure LF
  - `py_compile` (51 files): `51/51 PASS` (`exit 0`); `release_gate.py`: `RELEASE_GATE=PASS` (`exit 0`)
  - All 13 core/hardening suites + 9 isolated legacy suites (**22/22 suites PASS**, including `tests/test_restart_resilience.py` `FAILS=0`, `pytest tests/test_browser_ssrf_runtime.py -v` `38 passed in 39.55s`, `test_phase7.py` `FAILS=0`, zero production delta).
- **Handoff Notes:** `M0`–`M6` and `M-INV` Point 1 are complete and verified on `phase1-security-hardening`. Ready for **`G7` Merge & Release** (`v1.5.0-rc.1` or `v1.5.0`) or optional opt-in isolated funnel trace reproduction.

## 2026-12-06 — Session 9: G7 Prerelease Cut (`v1.5.0-rc.1`)
- **Focus:** Prepare `v1.5.0-rc.1` (`VERSION`, `CHANGELOG.md`, `release.yml`, AIDF docs), verify `release_gate.py --tag v1.5.0-rc.1` and `tests/test_release_gate.py`, merge into `main`, push + tag `v1.5.0-rc.1`, clean up `wt-phase1`, and restart local Windows services per user approval.

## 2026-12-07 — Session 10: `-rc.1` Fixes, Cross-Platform CI Green & Stable Release `v1.5.0`
- **Completed & Verified:**
  - Fixed `config.py` v1→v2 pending-migration backup spam (`create_backup=False` on preview), added Admin Dashboard `#migrationBanner` consent UI (`web/index.html`, `web/app.js`), fixed `start.ps1 -Status` `Get-PublicUrl`, and fixed CI test portability (`tests/test_guardrails.py`, `tests/test_phase8_context.py`, `tests/test_phase3.py`).
  - `Cross-Platform CI` run `47736025344` passed 100% on both `ubuntu-latest` (`1m36s`) and `windows-latest` (`2m38s`); live Windows MCP `initialize` & `tools/list` verified returning `62` tools.
  - Bumped `VERSION` to `1.5.0`, finalized `CHANGELOG.md` and `docs/TASKS.md` (`T-022` → `DONE`), tagged `v1.5.0`, and published GitHub Release `v1.5.0 - Gemini Agent` via `gh`.

## 2026-12-18 — Linux PC Server Migration Audit, Hardening & Codex Read-Only Review
- **Focus:** Migrate and validate production node on Linux PC server (`LinuxPCAgent`), clean up repository EOL churn and local artifacts, harden runtime permissions/autostart, and run an independent read-only Codex CLI analysis.
- **Completed & Verified:**
  - Rebuilt local `.venv` on Python `3.14.4` (`mcp==1.30.0`, `starlette==1.10.0`, `uvicorn==0.55.0`, `playwright==1.65.3`, `pillow==13.0.0`) and installed Playwright Chromium headless binary (`PLAYWRIGHT_OK`).
  - Normalized repository line endings via `.gitattributes` (`* text=auto`, `*.sh text eol=lf`), ignored `promo-video/` in `.gitignore`, and pushed housekeeping/state doc updates (`febd352` on `main`).
  - Configured Tailscale Funnel on HTTPS port `8443` (keeping port `443` free), tightened sensitive file permissions (`chmod 600` on token/config files), enabled `systemd --user` login autostart (`linger: yes`), updated local `config.json` (`notifications.provider: "linux"` + Linux denylist paths), and installed Linux desktop CLI helpers (`wl-clipboard`, `xclip`, `wmctrl`, `xdotool`).
  - Verified full test & diagnostic health: `29/29` suites in `tests/` **PASS** (`FAIL=0`), `release_gate.py` **PASS**, `node --check web/app.js` **OK**, and `doctor.py` **`PASS=18, WARN=1, FAIL=0`** (only `WARN` is expected `tailscale_tunnel owned_match` on port `8443`).
- **Codex Read-Only Analysis (`2026-12-18`):**
  - Executed `codex-analyze` (`read-only` sandbox, no secret inspection, no edits) and verified all four findings directly against source code (`F-01`–`F-04`), logging them as `REV-007`–`REV-010` (`Queued`) in `docs/REVISIONS.md`.
- **Handoff Notes:** Live runtime (`watchdog`, `server`, `admin`, Tailscale Funnel `:8443`) remained uninterrupted. Ready for user selection of which queued revisions (`REV-006`–`REV-010`) to plan and implement next.
- **Batch `B-004` (`REV-007`–`REV-010`) Implemented & Verified:**
  - `platform_os.py`: Added `_detect_linux_session_vars()` and preserved/reconstructed `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`, `XDG_SESSION_TYPE`, and `XDG_CURRENT_DESKTOP` in Linux `gui_env()` / `ensure_display_env()` while keeping `_SAFE_ENV_VARS` strict and secrets stripped.
  - `server.py`: Added `_is_loopback_host()` and `validate_startup_auth_binding()` fail-closed guard refusing non-loopback `HOST` binds when auth is disabled unless `GEMINI_AGENT_ALLOW_UNAUTH_NETWORK=1` is set.
  - `capabilities.py`: Removed unused `mss` branch and made Wayland screenshot detection session-aware (requires `grim` on pure Wayland; reports `xwayland_*` fallbacks only when `DISPLAY` is also present).
  - `requirements.txt` & `.github/workflows/security-gate.yml`: Documented Python `3.11`–`3.14` support and added `ubuntu-latest` Python `3.14` to the CI matrix.
  - Verified with `compileall`, `release_gate.py` (`PASS`), all `29/29` test suites (`PASS`, including new tests in `tests/test_linux_parity.py` and `tests/test_auth.py`), and `doctor.py` (`PASS=18, WARN=1, FAIL=0`); live services left untouched pending user commit/restart decision.

## 2026-12-18 — Release v1.8.0 (Batches B-005a, B-005b, B-006)
- **Focus:** Remediate GitHub Issues `#12`, `#9`, and `#2`, validate every batch with independent read-only **Codex CLI** reviews, and cut release **`v1.8.0`**.
- **Completed & Verified:**
  - **Batch `B-005a` (`REV-011`–`REV-015`, `REV-018`):** Fixed Cloudflare Quick Tunnel `--protocol http2` & local IPv4 targeting + stale log/state handling (`watchdog.py`, `start.sh`, `start.ps1`, `oauth_server.py`, `admin.py`); blocked Playwright `service_workers`, enforced fail-closed `tunnel.expose`, sanitized audit logs, trimmed `/health` reconnaissance metadata, hardened OAuth `_client_ip()` + DCR pruning, promoted `run_command` tier, and clipped raw `read_file` outputs.
  - **Batch `B-005b` (`REV-016`–`REV-017`):** Added quote-aware `_tokenize_shell_for_scope()`, `file://` URI & `${HOME:-...}` checks, hard-protected filename shell guards, cross-process OS locking (`fcntl.flock` / `msvcrt.locking` with 1-byte lock init & OSError contention discrimination), expandable/persistent approval UI cards, and `SECURITY.md` OS boundary documentation.
  - **Batch `B-006` (`REV-006`):** Added hot-reload `server.max_output_chars` (`500`–`200000`), `server.compact_output`, and `server.compact_output_chars` (`500`–`50000`), centralized `_shape_tool_result()` / `_clip()` / `_bound_json_string()` / streaming line-range `read_file()`, Dashboard **Tool Output & Context Guard** UI with blank numeric guard, and `tests/test_compact_output.py` (`22/22 PASS`).
  - **Verification:** `node --check web/app.js`, `compileall`, `release_gate.py --tag v1.8.0` (`PASS`), `30/30` test suites (`PASS`, `FAIL=0`), `git diff --check` exit `0`, and follow-up Codex CLI reviews cleared with 0 actionable blockers. Live runtime PIDs remained undisturbed.

## 2026-12-21 — Release v1.8.1 (Batch B-007: Issues #13, #14, #15 & PR #16)
- **Focus:** Audit all open GitHub issues (`#13`, `#14`, `#15`) and PRs (`#10`, `#11`, `#16`) jointly with **Codex CLI** (`read-only`), ship **`v1.8.1`**, and follow up on open PRs.
- **Completed & Verified:**
  - **PR `#16` / Issue `#14` (`9e9c741`):** Squash-merged fix preventing `install.ps1` subdirectory nesting on Windows upgrades, writing `tests/test_compact_output.py` fixture as UTF-8 bytes, and adding Windows upgrade regression coverage.
  - **Issue `#13` (`REV-019`, `94dc8da`):** Identified root cause of Default Policy UI revert & disconnects (`syncToolsDefaultPolicy()` reading `data.config` instead of top-level `GET /api/config`, plus `PUT /api/config` wiping omitted keys via `DEFAULT_CONFIG` merge). Added `_merge_config_patch()` in `admin.py`, fixed `web/app.js`, added narrow unauthenticated `HEAD /mcp -> 200` probe handling in `oauth_server.py` (keeping `POST`/`GET`/`DELETE /mcp` `401`), added Firefox ETP OAuth troubleshooting note in `README.md`, and added regression tests.
  - **Issue `#15` (`REV-021`, `94dc8da`):** Added `decode_process_bytes()` (`utf-8-sig` → `oem` → `mbcs` → `gbk` → `cp936` → `utf-8` replace) across `platform_os.py`, `doctor.py`, and `tools/productivity.py` plus UTF-8 replacement decoding in `tailscale_manager._run_cli()`, returned `WARN` on empty `icacls` output, passed `Win32_ProcessStartup { ShowWindow = [uint16]0 }` with fallback in `start.ps1`, and added `tests/test_platform_os.py` & `tests/test_doctor.py` (`D10a`/`D10b`) checks.
  - **Windows CI Follow-Up (`9fcd844`):** Fixed `tests/test_platform_os.py` stdout encoding (`ascii(...)`) and English Windows OEM codepage assertion; force-updated tag `v1.8.1` prior to release publication.
  - **Verification & Release:** `14` local test suites on CachyOS Linux `.venv` (Python `3.14.10`) `PASS`, `release_gate.py --tag v1.8.1` `PASS`, `Cross-Platform CI` (`#50823907507`) `PASS` across Ubuntu `3.11`–`3.14` & Windows `3.11`–`3.13` + `Browser SSRF`, `Release Assets` (`#50823913504`) `PASS` publishing `v1.8.1 - Gemini Agent` with 6 verified assets.
  - **GitHub Triage:** Closed Issues `#13`, `#14`, `#15` (`0` open issues remaining) and posted follow-up review comments on PR `#10` and PR `#11` (left open with `CHANGES_REQUESTED` outside `v1.8.1`).

## 2026-12-21 — Release v1.8.2 (Linux systemd WorkingDirectory & Watchdog PID Ownership)
- **Focus:** Pull `v1.8.1` onto Linux PC server, fix the `systemd --user` `bad-setting` unit error and stale `watchdog_pid` diagnostic warning, verify jointly with **Codex CLI** + live `systemd`, and release **`v1.8.2`**.
- **Completed & Verified (`6cb67b8`):**
  - `platform_os.py`, `tests/test_linux_parity.py`: Split `_systemd_path()` (unquoted literal path, CR/LF stripped, `%` → `%%`) from `_systemd_quote()` (quoted `ExecStart*` args). Empirically verified against live `systemctl --user start` across spaces, `%`, `\`, and `"` (disproving Codex CLI's `F-1` backslash-escaping suggestion).
  - `watchdog.py`, `doctor.py`, `tests/test_doctor.py`: Added cross-platform `_atomic_write_json()`, recorded `watchdog_pid=os.getpid()` directly from `watchdog.py` on startup and every heartbeat, preferred live `heartbeat.json` `watchdog_pid` in `doctor.py`, and added `D11` regression tests.
  - **Verification:** `30/30` test suites **PASS** (`FAIL=0`), `release_gate.py --tag v1.8.2` **PASS**, `tests/test_release_gate.py` **PASS**, live service restarted (`service_pids` **PASS**: `watchdog=25315, server=25317, admin=25327`, `doctor.py` `PASS=18, WARN=1, FAIL=0`).

## 2026-12-26 — Post-v1.8.2 Hardening, Cloudflare Named Tunnel, Issues #17/#18/#20/#21 & Backlog
- **Focus:** Land post-`v1.8.2` security/lifecycle hardening, migrate Linux production ingress to Cloudflare Named Tunnel, review PR `#22`, fix Issues `#17`/`#18`/`#20`/`#21` (jointly verified with **Codex CLI** and reporters), implement remaining backlog items, and restart `gemini-pc-agent.service`.
- **Completed & Verified (`origin/main` at `f18f08e`, no release tag):**
  - **Security & External MCP Hardening (`99624a3`..`a7d0808`):** Removed plaintext MCP bearer token from `logs/runtime.json` and `start.sh` argv, enforced atomic POSIX `0600` on `runtime.json`/`public-url.txt`/`mcp_servers.json`, constrained `auth.token_file`/`admin.token_file` beneath project root, refreshed `load_mcp_token()` on server restarts, isolated test logs (`requirements-dev.txt` wired into CI), and hardened `tools/mcp_bridge.py`, `tool_registry.py`, `security.py`, `server.py`, `admin.py`, and `web/` with fail-closed `ScopeKind.EXTERNAL` rules and `tests/test_external_mcp_hardening.py`.
  - **Lifecycle, Tailscale Diagnostics & Cloudflare Migration (`1c2e34f`, `966fe67`):** Added Linux `systemd --user`-aware control (`systemctl --user --no-block`), cross-platform single-instance lock (`logs/watchdog.lock`), rapid-crash backoff, localized **Restart MCP** UI (`tests/test_restart_resilience.py` `R7`–`R9`), idempotent `serve off` teardown, and `doctor.py` multi-IPv4 `public_funnel_ips` checks. Migrated Linux production node (`LinuxPCAgent`) to Cloudflare Named Tunnel **`agent-mcp.jalaludinamd.my.id`** (`cloudflared-gemini-pc-agent.service`, `tunnel.mode = "none"`) and retired Tailscale Funnel `8443`.
  - **Issues `#17`, `#18`, `#20`, `#21` (`5501321`, `8e26049`):** Offloaded synchronous MCP tools off the event loop in `PolicyFastMCP.add_tool()` (`_GUI_THREAD_LOCK` for GUI tools after Codex `F-01`), converted `wait_for_window`/`sleep_seconds` to `async def` (`12s`/`10s` caps), lowered default `sync_command_soft_timeout` `12 -> 8`, added proxy-free loopback-only redirect opener `urlopen_loopback_safe()` (after Codex `F-02`), guarded `cloudflared` teardown to `cloudflare` mode, added UTF-8 BOM temp `.ps1` execution + default `PYTHONIOENCODING=utf-8`, fixed `pc://memory` URI typo, returned `[Image, TextContent]` metadata from `take_screenshot`, added bounded `run_command` telemetry + `sanitize_log_detail()` truncation + opt-in `security.log_read_only_tools`, and wired `tests/test_issue_batch_fixes.py` into CI (`shell="cmd"` on Windows CI in `8e26049`).
  - **Backlog: Windows ACL Parity & KDE Wayland `spectacle` (`35f8040`, `f18f08e`):** Hardened `restrict_file_permissions()` (`USERDOMAIN\USERNAME` fallback), cleared stale explicit ACEs in `new-token.ps1`, invoked `restrict_file_permissions()` inside Windows `0600` atomic writers and `start.ps1` (`Restrict-SensitiveFileAcl`), expanded `doctor.py` broad-ACE and sensitive-file checks, added native KDE Wayland `spectacle` screenshot support (`platform_os.py`, `capabilities.py`), and scoped the `Popen` mock in `tests/test_tailscale_isolation.py` strictly to `spawn_tunnel()`.
  - **Verification & Live Restart:** Cross-Platform CI (`f18f08e`, Run **`#51958168512`**) **PASS** (`9/9` jobs green across Ubuntu `3.11`–`3.14`, Windows `3.11`–`3.13` incl. PowerShell AST, and Browser SSRF). Controlled restart of `gemini-pc-agent.service` (`2026-12-26 20:34:32 WIB`, PID `128891`; `cloudflared-gemini-pc-agent.service` untouched): `127.0.0.1:8767/health`, `127.0.0.1:8768/health`, and `https://agent-mcp.jalaludinamd.my.id/health` HTTP `200`, `doctor.py` `PASS=18, WARN=1, FAIL=0`.
  - **GitHub Triage:** Closed Issues **`#17`, `#18`, and `#20`** as `completed` following `@mingyueYZ` Windows verification; left `#21` open pending `@bear9907` confirmation and `#19` open alongside **PR `#22`** (`CHANGES_REQUESTED`; `@sep-zxy` replied `2026-12-26` preparing updates).

## 2026-12-27 — PR #22 Re-Review, CI & Squash-Merge (Fixes #19)
- **Focus:** Re-review PR `#22` (`ce1e62d` by `@sep-zxy`) jointly with **Codex CLI** (`read-only`), approve and watch fork Cross-Platform CI (`#51976386286`), squash-merge onto `main`, rebase local docs, and verify locally.
- **Completed & Verified:**
  - Confirmed all review blockers resolved (`pos.filter_subprocess_env()`, `_clean_filter()`, empty-name guard in `click_element`, pre-`BoundingRectangle` filtering, standalone `unittest` `tests/test_uia.py` wired into `.github/workflows/security-gate.yml`).
  - **Codex CLI cross-check:** Confirmed pre-limit filtering design, allowlist safety, and standalone test compatibility; noted non-string input robustness is already enforced upstream by `PolicyFastMCP` Pydantic validation on `str` annotations.
  - Approved & ran fork Cross-Platform CI Run **`#51976386286`**: **`9/9` PASS** (`ubuntu-latest` `3.11`–`3.14`, `windows-latest` `3.11`–`3.13`, `Browser SSRF`).
  - Approved and squash-merged **PR `#22`** (`b38ceea`), automatically closing **Issue `#19`** as `COMPLETED`.
  - Rebased local `main` onto `origin/main` (`3dc9194`), ran `py_compile`, `release_gate.py` (`RELEASE_GATE=PASS`, `63` Python files), and `tests/test_uia.py -v` (`Ran 5 tests in 0.004s — OK`).
  - Updated `CHANGELOG.md`, `docs/CURRENT-STATE.md`, `docs/NEXT-ACTIONS.md`, and Shared Memory vault (`1` open issue left: `#21`). Live services untouched.
  - **Release `v1.9.0`:** Bumped `VERSION` to `1.9.0`, promoted `## [Unreleased]` to `## [1.9.0] — 2026-12-27` in `CHANGELOG.md`, validated `release_gate.py --tag v1.9.0`, tagged `v1.9.0` (`v1.9.0 - Gemini Agent`), pushed `main` + `v1.9.0`, and triggered `Release Assets` publication (live services untouched).

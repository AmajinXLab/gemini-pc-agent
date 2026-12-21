# Revisions Log — Gemini PC Agent

> Protocol: Log all user change requests or UI/UX/behavior revisions here as `Queued` first (no immediate coding). Ask if there are more revisions, draft one consolidated batch plan (`Planned`), obtain explicit user approval, then implement, verify, and update to `Done`.

## Revision Queue & History

| ID | Date | Area / Screen | Revision Summary | Batch Ref | Status | Verification / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| REV-001 | 2026-12-07 | Admin Dashboard (`web/`) | Simplify & deduplicate dashboard into 7 main tabs with sub-tabs (remove Quick Controls, duplicate Restart/Check Public/Security Profile/Default Policy/actions.log) | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`, `tests/test_auth.py` `Failures: 0`); uncommitted. |
| REV-002 | 2026-12-07 | Admin Dashboard (`web/app.js`) | Persist active tab, sub-tab, and selected log file in `localStorage` + URL hash across page refresh | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`); uncommitted. |
| REV-003 | 2026-12-07 | Logs Tab (`web/index.html`, `web/app.js`) | Add realtime live auto-refresh (2s polling + auto-scroll for System Logs, live SSE append for Audit Log) | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`); uncommitted. |
| REV-004 | 2026-12-07 | Fresh Install / Config (`config.example.json`, `release_gate.py`) | Fix Issue #1 fresh-install bug: update `config.example.json` to `"version": 2`, enforce `version == SCHEMA_VERSION` in `release_gate.py`, and reply to GitHub Issue #1 | B-002 | Done | Verified via `release_gate.py`, `test_release_gate.py`, `test_phase0_security.py`. |
| REV-005 | 2026-12-10 | Linux Watchdog (`watchdog.py`, `tests/test_linux_parity.py`) | Fix Linux MCP `/<token>/mcp` 404 after full restart by preserving `GEMINI_AGENT_TOKEN` in `spawn_server()` sanitized `pos.gui_env()` while keeping other secrets and `spawn_admin()` stripped; prepare `v1.6.1` hotfix | B-003 | Done | Verified locally (`py_compile`, `test_linux_parity.py` `FAILS=0`, `test_restart_resilience.py` `FAILS=0`, `test_release_gate.py` `FAILS=0`, `release_gate.py --tag v1.6.1` `PASS`); released in `v1.6.1`. |
| REV-006 | 2026-12-11 | MCP Output / Config (`server.py`, `config.py`, `config.example.json`, `web/index.html`, `tests/test_compact_output.py`) | Add configurable tool output truncation limit and optional compact-output mode to slow down Gemini Web context growth and reduce mid-run context compression disconnects (GitHub Issue #2) | B-006 | Done | Verified locally (`test_compact_output.py` `22/22 PASS`, `30/30` suites `PASS`, `release_gate.py --tag v1.8.0` `PASS`, Codex CLI cleared); released in `v1.8.0`. |
| REV-007 | 2026-12-18 | Linux GUI / Systemd Env (`platform_os.py`, `tests/test_linux_parity.py`) | Preserve/reconstruct `XDG_RUNTIME_DIR` and `DBUS_SESSION_BUS_ADDRESS` in `gui_env()` so Wayland clipboard (`wl-clipboard`) and desktop notifications (`notify-send`) work reliably under `systemd --user` (Codex F-02, HIGH) | B-004 | Done | Verified locally (`test_linux_parity.py` `FAILS=0`, `test_phase0_security.py` `FAILS=0`); committed on `main`. |
| REV-008 | 2026-12-18 | MCP Server Startup Auth (`server.py`, `tests/test_auth.py`) | Fail closed on startup if binding a non-loopback `HOST` without authentication enabled unless explicitly opted in (Codex F-01, HIGH) | B-004 | Done | Verified locally (`test_auth.py` `Failures: 0`, `test_restart_resilience.py` `FAILS=0`); committed on `main`. |
| REV-009 | 2026-12-18 | Wayland Capability Detection (`capabilities.py`, `tests/test_linux_parity.py`) | Make Wayland screenshot capability detection backend-aware to avoid false-positive PIL/mss advertising on GNOME Wayland (Codex F-03, MEDIUM) | B-004 | Done | Verified locally (`test_linux_parity.py` `FAILS=0`, `doctor.py` reports `xwayland_pillow` when `DISPLAY` present); committed on `main`. |
| REV-010 | 2026-12-18 | Dependencies & CI (`requirements.txt`, `.github/workflows/security-gate.yml`) | Declare supported Python version range and evaluate adding Python 3.14 to CI matrix (Codex F-04, MEDIUM) | B-004 | Done | Verified locally (`release_gate.py` `PASS`, `29/29` suites `PASS` on Python `3.14.4`); committed on `main`. |
| REV-011 | 2026-12-18 | Cloudflare Quick Tunnel (`watchdog.py`, `start.ps1`, `start.sh`, `oauth_server.py`, `admin.py`) | Fix Issue #12: invoke `cloudflared` with `--protocol http2` and `http://127.0.0.1:{port}`, clear stale tunnel logs before restart, and sync active Quick Tunnel URL/mode to Dashboard & OAuth metadata | B-005a | Done | Verified locally (`test_tailscale_isolation.py` `51/51`, `test_oauth21.py` `PASS`, `bash -n *.sh`); released in `v1.8.0`. |
| REV-012 | 2026-12-18 | Browser SSRF & Config Fail-Closed (`tools/browser.py`, `config.py`) | Fix Issue #9 M5 & M4: set `service_workers="block"` in browser context and fail-closed invalid `tunnel.expose` to `"private"` | B-005a | Done | Verified locally (`test_phase0_security.py` `FAILS=0`, `test_browser_ssrf_runtime.py` `PASS`); released in `v1.8.0`. |
| REV-013 | 2026-12-18 | Audit & Action Log Sanitization (`server.py`, `security.py`) | Fix Issue #9 M2 & Low: sanitize command strings via `sanitize_output()` and escape raw newlines before writing to `logs/actions.log` | B-005a | Done | Verified locally (`test_phase0_security.py` `FAILS=0`); released in `v1.8.0`. |
| REV-014 | 2026-12-18 | Public Health Endpoint (`server.py`) | Fix Issue #9 M3: trim local host/path metadata (`sys.executable`, `platform`, `display_server`, full `node`) from unauthenticated `/health` response | B-005a | Done | Verified locally (`test_oauth21.py` `PASS`, `test_restart_resilience.py` `PASS`); released in `v1.8.0`. |
| REV-015 | 2026-12-18 | OAuth Rate-Limit & DCR Bounds (`oauth_server.py`) | Fix Issue #9 M6: stop trusting raw `X-Forwarded-For` for consent/DCR rate limits and cap/prune registered DCR clients in `oauth_store.json` | B-005a | Done | Verified locally (`test_oauth21.py` `PASS`); released in `v1.8.0`. |
| REV-016 | 2026-12-18 | Shell Containment & Token Protection (`security.py`, `SECURITY.md`) | Fix Issue #9 H1 & H2: harden `_command_stays_in_projects()` with quote-aware tokenizer (blocking `//`, `<`, `>`, `%VAR%`, `$env:`, UNC, drive-relative escapes), block protected token filenames in shell commands, and document OS user-boundary semantics | B-005b | Done | Verified locally (`test_phase0_security.py` `FAILS=0`); released in `v1.8.0`. |
| REV-017 | 2026-12-18 | Approval Locking & Preview UX (`security.py`, `web/app.js`) | Fix Issue #9 M7 & M1: add cross-process OS file lock (`fcntl`/`msvcrt`) on `approvals/pending.json`, expose expandable full command preview (up to `8000` chars) with truncation badge in approval UI, and show clear expired-ticket guidance | B-005b | Done | Verified locally (`test_phase0_security.py` `FAILS=0`, `node --check web/app.js`); released in `v1.8.0`. |
| REV-018 | 2026-12-18 | Tool Risk Tier & Output Clipping (`tool_registry.py`, `server.py`) | Fix Issue #9 Low: promote `run_command` risk tier to `DESTRUCTIVE` and apply consistent output clipping on `read_file` raw branch | B-005a | Done | Verified locally (`test_phase0_security.py` `FAILS=0`); released in `v1.8.0`. |
| REV-019 | 2026-12-21 | Config API, OAuth HEAD Probe & Docs (`admin.py`, `web/app.js`, `oauth_server.py`, `README.md`, `tests/test_tailscale_isolation.py`, `tests/test_oauth21.py`) | Fix Issue #13: deep-merge partial `PUT /api/config` payloads (`_merge_config_patch`), fix `syncToolsDefaultPolicy()` reading top-level `GET /api/config`, handle unauthenticated `HEAD /mcp` probes with empty `200 OK` + RFC 9728 headers while keeping `POST`/`GET`/`DELETE` `401`, and add Firefox ETP OAuth troubleshooting note | B-007 | Done | Verified locally (`test_tailscale_isolation.py`, `test_oauth21.py` `40/40`) and CI green on `v1.8.1`. |
| REV-020 | 2026-12-21 | Windows Upgrade & CRLF Test (`install.ps1`, `tests/test_compact_output.py`, `tests/test_installer_integrity.py`) | Fix Issue #14 via PR `#16` (`@kiqicc`): copy release entries directly into `$TargetDir` to prevent subdirectory nesting on upgrades, write compact-output fixture as UTF-8 bytes, and add Windows upgrade regression test | B-007 | Done | Merged via PR `#16` (`9e9c741`); released in `v1.8.1`. |
| REV-021 | 2026-12-21 | Windows Subprocess Decoding & Startup (`platform_os.py`, `doctor.py`, `tools/productivity.py`, `tailscale_manager.py`, `start.ps1`, `tests/test_platform_os.py`, `tests/test_doctor.py`) | Fix Issue #15: add `decode_process_bytes()` (`utf-8-sig` → `oem` → `mbcs` → `gbk` → `cp936` → `utf-8` replace) and UTF-8 replacement decoding in `tailscale_manager._run_cli()`, return `WARN` on empty `icacls` output, and pass `Win32_ProcessStartup { ShowWindow = [uint16]0 }` with safe fallback in `start.ps1` | B-007 | Done | Verified locally and CI green across Ubuntu `3.11`–`3.14` & Windows `3.11`–`3.13` (after `9fcd844` stdout `ascii()`/OEM-locale test fix); released in `v1.8.1`. |

**Allowed Statuses:** `Queued` | `Planned` | `In Progress` | `Done` | `Deferred` | `Rejected`

---

## Consolidated Batch Plans

### Batch `B-001` — Admin Dashboard Simplification & Realtime Logs
- **Items**: `REV-001`, `REV-002`, `REV-003`
- **Files**: `web/index.html`, `web/app.js`, `web/style.css`, `web/i18n.js`
- **Status**: `Done` (committed & pushed in `2eb5bee`, released in `v1.5.1`).

### Batch `B-002` — Fresh-Install Schema Version Fix (Issue #1)
- **Items**: `REV-004`
- **Files**: `config.example.json`, `release_gate.py`, `docs/REVISIONS.md`
- **Status**: `Done` (verified via `release_gate.py`, `test_release_gate.py`, and `test_phase0_security.py`).

### Batch `B-004` — Linux/Wayland & Security Audit Hardening
- **Items**: `REV-007` (HIGH), `REV-008` (HIGH), `REV-009` (MEDIUM), `REV-010` (MEDIUM)
- **Files**: `platform_os.py`, `server.py`, `capabilities.py`, `requirements.txt`, `.github/workflows/security-gate.yml`, `tests/test_linux_parity.py`, `tests/test_auth.py`
- **Status**: `Done` (verified locally via `compileall`, `release_gate.py` `PASS`, `29/29` test suites `PASS`, and `doctor.py` `PASS=18, WARN=1, FAIL=0`; committed on `main`).

### Batch `B-005a` — Cloudflare Quick Tunnel Fix (Issue #12) & Security Quick Wins (Issue #9)
- **Items**: `REV-011`, `REV-012`, `REV-013`, `REV-014`, `REV-015`, `REV-018`
- **Files**: `watchdog.py`, `start.ps1`, `start.sh`, `admin.py`, `oauth_server.py`, `tools/browser.py`, `config.py`, `security.py`, `server.py`, `tool_registry.py`, `tests/test_tailscale_isolation.py`, `tests/test_oauth21.py`, `tests/test_phase0_security.py`
- **Status**: `Done` (verified locally via `bash -n`, `compileall`, `release_gate.py` `PASS`, `30/30` test suites `PASS`, `doctor.py` `PASS=18, WARN=1, FAIL=0`, and Codex CLI review `0 blockers`; released in `v1.8.0`).

### Batch `B-005b` — Deep Shell Containment & Cross-Process Approval Lock (Issue #9 `H1`, `H2`, `M1`, `M7`)
- **Items**: `REV-016`, `REV-017`
- **Files**: `security.py`, `web/app.js`, `SECURITY.md`, `tests/test_phase0_security.py`
- **Status**: `Done` (verified locally via `node --check`, `compileall`, `release_gate.py` `PASS`, `30/30` test suites `PASS`, `doctor.py` `PASS=18, WARN=1, FAIL=0`, and Codex CLI re-review `0 blockers`; released in `v1.8.0`).

### Batch `B-006` — Configurable Output Truncation & Compact Output Mode (Issue #2)
- **Items**: `REV-006`
- **Files**: `config.py`, `config.example.json`, `server.py`, `web/index.html`, `web/app.js`, `tests/test_compact_output.py`
- **Status**: `Done` (verified locally via `compileall`, `node --check`, `test_compact_output.py` `22/22 PASS`, `release_gate.py --tag v1.8.0` `PASS`, `30/30` test suites `PASS`, and Codex CLI verification `0 blockers`; released in `v1.8.0`).

### Batch `B-007` — Config Integrity, OAuth HEAD Probe, Windows Upgrade & Locale Fixes (Issues `#13`, `#14`, `#15` & PR `#16`)
- **Items**: `REV-019`, `REV-020`, `REV-021`
- **Files**: `admin.py`, `web/app.js`, `oauth_server.py`, `README.md`, `install.ps1`, `platform_os.py`, `doctor.py`, `tools/productivity.py`, `tailscale_manager.py`, `start.ps1`, `tests/test_tailscale_isolation.py`, `tests/test_oauth21.py`, `tests/test_compact_output.py`, `tests/test_installer_integrity.py`, `tests/test_platform_os.py`, `tests/test_doctor.py`
- **Status**: `Done` (merged PR `#16` in `9e9c741`, shipped `94dc8da` + Windows CI test fix `9fcd844`, `Cross-Platform CI` `#50823907507` `PASS`, `Release Assets` `#50823913504` `PASS`; released in `v1.8.1`).

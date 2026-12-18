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
| REV-006 | 2026-12-11 | MCP Output / Config (`server.py`, `config.py`, `web/`, tools) | Add configurable tool output truncation limit and optional compact-output mode to slow down Gemini Web context growth and reduce mid-run context compression disconnects (GitHub Issue #2) | TBD | Queued | Logged per Revision Batching workflow; awaiting any additional batch items before planning. |
| REV-007 | 2026-12-18 | Linux GUI / Systemd Env (`platform_os.py`, `tests/test_linux_parity.py`) | Preserve/reconstruct `XDG_RUNTIME_DIR` and `DBUS_SESSION_BUS_ADDRESS` in `gui_env()` so Wayland clipboard (`wl-clipboard`) and desktop notifications (`notify-send`) work reliably under `systemd --user` (Codex F-02, HIGH) | B-004 | Done | Verified locally (`test_linux_parity.py` `FAILS=0`, `test_phase0_security.py` `FAILS=0`); committed on `main`. |
| REV-008 | 2026-12-18 | MCP Server Startup Auth (`server.py`, `tests/test_auth.py`) | Fail closed on startup if binding a non-loopback `HOST` without authentication enabled unless explicitly opted in (Codex F-01, HIGH) | B-004 | Done | Verified locally (`test_auth.py` `Failures: 0`, `test_restart_resilience.py` `FAILS=0`); committed on `main`. |
| REV-009 | 2026-12-18 | Wayland Capability Detection (`capabilities.py`, `tests/test_linux_parity.py`) | Make Wayland screenshot capability detection backend-aware to avoid false-positive PIL/mss advertising on GNOME Wayland (Codex F-03, MEDIUM) | B-004 | Done | Verified locally (`test_linux_parity.py` `FAILS=0`, `doctor.py` reports `xwayland_pillow` when `DISPLAY` present); committed on `main`. |
| REV-010 | 2026-12-18 | Dependencies & CI (`requirements.txt`, `.github/workflows/security-gate.yml`) | Declare supported Python version range and evaluate adding Python 3.14 to CI matrix (Codex F-04, MEDIUM) | B-004 | Done | Verified locally (`release_gate.py` `PASS`, `29/29` suites `PASS` on Python `3.14.4`); committed on `main`. |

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

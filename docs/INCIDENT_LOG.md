# Gemini PC Agent — Incident Register

**Last Updated:** 2026-12-04
**Audit Baseline:** `main` at `41cfdef` (`v1.4.0`, Windows workspace `<windows-dev-workspace>`)
**Policy:** An incident is **never** marked `RESOLVED` or `VERIFIED FIXED` merely because code was analyzed or changed. Resolution requires passing its corresponding acceptance tests.

---

## Summary Table

| ID | Incident Title | Priority | Root-Cause Confidence | Status | Roadmap Phase |
|---|---|---|---|---|---|
| `INC-001` | Tailscale HTTPS port conflict with OpenCode | **P0** | High (confirmed in source) | `OPEN` | Phase 1 |
| `INC-002` | MCP server becomes unresponsive during hanging SFTP command | **P0** | Medium–High (blocking & pipe pattern confirmed; event-loop profiling pending) | `OPEN` | Phase 2 |
| `INC-003` | Gemini Web request timeout around 20 seconds | **P0** | High (empirical ~20s limit + missing soft timeout in source) | `OPEN` | Phase 2 |
| `INC-004` | Gemini Web blocks file-writing arguments containing local URLs | **P1** | Medium (observed gateway behavior; no local template mechanism in source) | `OPEN` | Phase 3 |
| `INC-005` | Linux/Windows feature, identity, capability, and installer differences | **P1** | High (8 concrete gaps confirmed in source) | `OPEN` | Phase 4 |
| `INC-006` | Scheduler executes commands outside the normal MCP tool policy pipeline | **P0** | High (confirmed in source) | `OPEN` | Phase 0 / Phase 2 |
| `INC-007` | Security defaults permit broad access without approval (plus catalog/config gaps) | **P0** | High (confirmed in source) | `OPEN` | Phase 0 |
| `INC-008` | Gemini Web / `WindowsPCAgent` connection interruption after Dashboard restart (2026-12-04) | **P0** | Low–Medium (**Hypothesis only** — root cause not proven) | `OPEN / UNDER INVESTIGATION` | Investigation / Operational Reliability |

---

## Detailed Incident Records

### INC-001 — Tailscale HTTPS Port Conflict with OpenCode

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed by static source audit on 2026-12-04; reproduced by user)
- **Symptoms:** Starting or stopping Gemini PC Agent overwrites or disables Tailscale Serve/Funnel mappings on HTTPS port `443` owned by unrelated local services (such as OpenCode), or mistakenly treats an unrelated service's port mapping as Gemini PC Agent's own active funnel.
- **Actual Evidence (Source `2026-12-04`):**
  - `config.py:48-52` & `config.example.json:11-15`: `tunnel` section lacks `https_port` and `force_overwrite`.
  - `watchdog.py:197-199`: invokes `[ts_bin, sub, "--bg", str(target)]` with implicit port `443` and without explicit `127.0.0.1:<target>`.
  - `watchdog.py:225-247` (`tailscale_funnel_configured`): returns `True` if *any* entry in `Web` contains `"Handlers"`, without verifying HTTPS port, backend target, or Serve vs Funnel mode.
  - `start.ps1:140-144, 296-301`: unconditionally executes `tailscale funnel --https=443 off` / `serve --https=443 off` on stop and private mode without verifying ownership.
  - `start.sh:99-102, 205`: `stop_all()` runs `tailscale funnel --https=443 off` and `tailscale serve --https=443 off` unconditionally—and is called at the **start** of `./start.sh` (`L205`).
  - `start.sh:252-284`: builds `public-url.txt` from `Self.DNSName` only, always omitting non-443 ports; `start.ps1:87-105` picks the first `AllowFunnel`/`Web` entry indiscriminately.
- **Affected Components:** `config.py`, `config.example.json`, `watchdog.py`, `start.ps1`, `start.sh`, `admin.py`, `web/index.html`, `web/app.js`.
- **Required Acceptance Tests:**
  - Existing OpenCode mapping on `443` remains intact across start/restart/stop.
  - Existing private Serve mapping is never converted to public Funnel.
  - Free `8443` port configures cleanly and produces matching `public-url.txt` with `:8443`.
  - Conflicting `8443` port aborts safely; all ports occupied fails safely.
  - Stop/uninstall removes only mappings positively owned by Gemini PC Agent.
- **Verification Limitations:** Live Tailscale CLI mutation/inspection tests were intentionally skipped to preserve the active Gemini Web Tailscale Funnel (`NO MCP RESTART`).

---

### INC-002 — MCP Server Unresponsive During Hanging SFTP Command

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `Medium–High` (synchronous subprocess & missing process-tree/Job Object termination confirmed in source; FastMCP `1.30.0` event-loop thread offloading requires controlled profiling)
- **Symptoms:** Executing a hanging command (such as an interactive/stalled `sftp` session) via `run_command` causes the MCP server to stall or stop responding cleanly, and descendant processes can survive timeout or hold stdout/stderr pipes open.
- **Actual Evidence (Source `2026-12-04`):**
  - `server.py:299-350` (`run_command`): synchronous `def run_command(...)` calls `subprocess.run(argv, cwd=workdir, capture_output=True, timeout=timeout, **pos.subprocess_popen_kwargs(no_window=True))` (`L325-331`) with default `timeout=120` (max `900`), `detached=False`, and in-memory `capture_output=True`.
  - On `subprocess.TimeoutExpired`, Python's `subprocess.run()` kills only the direct shell process (`powershell.exe`/`cmd.exe`/`bash`), not grandchild processes holding inherited stdout/stderr pipes open.
  - `platform_os.py:62-71`: Windows uses `CREATE_NO_WINDOW` / `CREATE_NEW_PROCESS_GROUP` without Windows Job Objects (`KILL_ON_JOB_CLOSE`).
  - `platform_os.py:394-423` (`terminate_pid`): Linux sends a single signal (`SIGTERM` or `SIGKILL`) via `os.killpg` without graceful `SIGTERM` → `SIGKILL` escalation.
  - `tools/jobs.py:69-161`: separate `Popen` queue lacks hard execution timeouts, concurrency limits, and orphan reconciliation after restarts.
- **Affected Components:** `server.py`, `tools/jobs.py`, `platform_os.py`, `watchdog.py`, `config.py`.
- **Required Acceptance Tests:**
  - Run a 60-second command concurrently with `get_system_info` / `/health` and verify immediate responsiveness.
  - Simulate a hanging SFTP-like child process tree; verify cancellation and hard timeout terminate every descendant with zero surviving child processes.
- **Verification Limitations:** Live hang profiling against the active MCP server is `BLOCKED — USER APPROVAL REQUIRED`.

---

### INC-003 — Gemini Web Request Timeout Around 20 Seconds

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (empirical ~20s Gemini Web tool timeout observed + absence of soft response timeout confirmed in source)
- **Symptoms:** Synchronous MCP tool calls running longer than ~20 seconds hit Gemini Web's client/gateway request deadline (`DEADLINE_EXCEEDED` at `20000ms`), failing the turn even though the local command is still running or could complete asynchronously.
- **Actual Evidence (Source `2026-12-04`):**
  - `config.py:40-47`: no `server.sync_command_soft_timeout` setting exists.
  - `server.py:103-104, 302, 313`: `run_command` defaults to blocking for `120` seconds (up to `900` seconds) with no early handoff to a managed `job_id`.
  - Observed empirically during this audit cycle: Gemini Web MCP client enforces a `20000ms` tool call deadline.
- **Affected Components:** `server.py`, `config.py`, `config.example.json`, `tools/jobs.py`.
- **Required Acceptance Tests:**
  - Run a 25-second command with `sync_command_soft_timeout=12`: verify early response (<20s) containing valid `job_id`, status, and partial output.
  - Verify the job keeps running to completion and `get_job_output(job_id)` returns partial and final output.
- **Verification Limitations:** Live gateway timeout timing cannot be modified locally; mitigation relies on returning `<14s` with managed job continuation.

---

### INC-004 — Gemini Web Blocks File-Writing Arguments Containing Local URLs

- **Priority:** `P1`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `Medium` (observed by user at Gemini Web gateway; absence of local placeholder substitution confirmed in source)
- **Symptoms:** Tool calls sent from Gemini Web whose file content arguments contain local URLs (`http://127.0.0.1:...`, `localhost`, or private Tailscale URLs) can be blocked by upstream Gemini Web safety/URL filters.
- **Actual Evidence (Source `2026-12-04`):**
  - `server.py:499-518` (`write_file`), `tools/files_ext.py:24-66` (`edit_file`), `tools/productivity.py:155-169` (`memory_write`): no local template placeholder substitution or `write_template_file` tool exists.
  - Only `admin.py:914-993` (`api_templates_*`) parses `{{key}}` placeholders, and it is exclusively for Dashboard `run_command` templates (`templates.json`), not file writing.
  - Additional file-writing reliability gaps noted in source: `write_file` (`server.py:514-515`) and `edit_file` (`tools/files_ext.py:60`) perform non-atomic truncate-in-place writes.
- **Affected Components:** `server.py`, `tools/files_ext.py`, `security.py`, `config.py`, `tests/`.
- **Required Acceptance Tests:**
  - Sending an approved non-secret placeholder (e.g., `{{GPA_LOCAL_AGENT_URL}}`) resolves locally to the configured value without Base64 obfuscation.
  - Unknown placeholders are rejected in strict template mode.
  - Protected paths, Access Scope, Undo snapshots, audit logging, and secret redaction remain fully enforced.
- **Verification Limitations:** Live gateway filter reproduction requires harmless fixtures submitted through Gemini Web; no live mutation test was run during audit.

---

### INC-005 — Linux/Windows Feature, Identity, Capability, and Installer Differences

- **Priority:** `P1`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed directly in repository source on 2026-12-04)
- **Symptoms:** Cross-platform behavior diverges between Windows and Linux across node identity, advertised tool capabilities, Linux autostart lifecycle, status checks, and Dashboard UI labels.
- **Actual Evidence (Source `2026-12-04` — Repository Only; Live Linux Deployment Untouched):**
  - Hardcoded identity `"WindowsPCAgent"` (`server.py:205, 1212, 1233`) and `"WindowsPCAgentAdmin"` (`admin.py:434, 1807`) on all platforms.
  - `PolicyFastMCP.list_tools()` (`server.py:113-120`) does not filter Windows-only UIA tools (`inspect_ui`, `click_element` — `tools/uia.py:107-112`) or headless-incompatible GUI tools.
  - No standalone `install-autostart.sh` CLI script exists (Windows has `install-autostart.ps1`).
  - `platform_os.py:1006`: `set_autostart(enabled=False)` runs `systemctl --user disable --now`, which **immediately stops the running Linux agent/Dashboard**.
  - `platform_os.py:987-999`: generated `gemini-pc-agent.service` executes `watchdog.py` directly (unquoted `ExecStart`), bypassing `start.sh` and `logs/runtime.json` generation, and uses `After=network-online.target` inside a user-level systemd unit without validating distribution ordering.
  - `start.sh:119-161` (`--status`) omits public health probing (`start.ps1:217-234` probes `PublicURL/health`), and `start.sh:252-284` omits non-443 ports when writing `public-url.txt`.
  - Dashboard frontend hardcodes Windows strings: `"Windows Autostart: ..."` (`web/app.js:1472`), `"Drive X:\"` (`web/app.js:229`), `"PowerShell command"` (`web/index.html:845`), and `"Tools (61)"` (`web/index.html:143`).
- **Affected Components:** `server.py`, `platform_os.py`, `admin.py`, `config.py`, `start.sh`, `start.ps1`, `web/index.html`, `web/app.js`, `SECURITY.md`.
- **Required Acceptance Tests:**
  - Windows keeps all supported features without regression.
  - Linux reports `LinuxPCAgent` (or configured `server.name`) and hides unavailable Windows UIA tools in `list_tools()`.
  - Linux autostart unit survives reboot when enabled, and disabling autostart neither stops active services nor deletes user data.
  - Dashboard accurately renders platform identity, capabilities, and autostart backend.
- **Verification Limitations:** Audit is based strictly on Windows repository source; the Linux deployment at `<linux-deploy-dir>` (currently on `v1.4.0`) was not modified or tested.

---

### INC-006 — Scheduler Executes Commands Outside the Normal MCP Tool Policy Pipeline

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed directly in source on 2026-12-04)
- **Symptoms:** Scheduled tasks run by `watchdog.py` bypass the MCP tool policy, Access Scope, command denylist re-validation, approval queue, audit log (`logs/actions.log`), and secret sanitization.
- **Actual Evidence (Source `2026-12-04`):**
  - `watchdog.py:289-333` (`_exec_scheduled_task`): directly runs `subprocess.run(argv, ..., timeout=300)` inside a daemon thread (`L378`). It never calls `security.check_command()`, `security.effective_policy()`, `security.check_access_scope()`, `security.request_approval()`, `security.audit_log()`, or `security.sanitize_output()`.
  - `watchdog.py:324`: writes raw, unsanitized `out_tail` directly into `tasks.json`.
  - `admin.py:1178`: validates `security.check_command()` only at task-creation time (`POST /api/tasks`), not at execution time, and `admin.py:1231` (`POST /api/tasks/{id}/run`) delegates to `tools/jobs.py:77` which checks only `check_command()`, bypassing `effective_policy`, `check_access_scope`, and approval.
  - Compounding P0 risk (`INC-007` / `P0-05`): `tasks.json` is not protected from `write_file`/`edit_file`, meaning a file-write tool call could inject arbitrary scheduled commands executed within ≤30 seconds (`watchdog.py:507`).
- **Affected Components:** `watchdog.py`, `admin.py`, `tools/jobs.py`, `security.py`, `tasks.json`.
- **Required Acceptance Tests:**
  - Scheduled task execution passes through the shared Process Supervisor and enforces `check_command`, policy, working directory/Access Scope validation, approval rules, audit logging, and secret redaction.
  - `tasks.json` is blocked from modification via ordinary filesystem tools.
- **Verification Limitations:** Static code audit only; no live exploit or runtime mutation test was executed.

---

### INC-007 — Security Defaults Permit Broad Access Without Approval

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed directly in source on 2026-12-04)
- **Symptoms:** Fresh installations expose full unrestricted shell, file, and GUI control without approval, while several policy edge cases allow bypassing `read_only`, Access Scope, or configuration protection.
- **Actual Evidence (Source `2026-12-04`):**
  - `config.py:65-86` & `config.example.json:28-63`: `default_policy: "allow"`, `path_allowlist: []`, `require_approval: False`, `access_scope.mode: "full"`.
  - `security.py:180-197` (`effective_policy`): unknown/unregistered tools fall back to `default_policy` (`"allow"` by default) instead of `"deny"`.
  - `admin.py:770-775` (`api_tools_policy_put`, `preset == "read_only"`): sets `default_policy = "allow"` and only denies items listed in `TOOL_CATALOG`, leaving external MCP tools or newly added tools executable (contradicts `profiles.py:46-55` which uses `default_policy = "deny"`).
  - `security.py:357-501` (`check_access_scope`): external MCP tools (`<server_id>__<tool>`) match none of the built-in tool sets and fall through to `return True, "", args` at `L501`.
  - `security.py:47-51, 523-566` & `platform_os.py:1038-1066`: `HARD_PROTECTED_FILENAMES` only protects `secret-token.txt`, `admin-token.txt`, and `admin-totp.txt`. `config.json`, `mcp_servers.json`, `tasks.json`, `profiles.json`, `prompts.json`, `AGENT_RULES.md`, and `.env` are writable/editable/deletable via ordinary filesystem tools (`server.py:143-155, 499-518, 621-662`, `tools/files_ext.py:24-66`).
  - `security.py:546`: `_is_within(target, ep)` checks only `target ⊆ protected`, not `protected ⊆ target`, allowing `delete_path(recursive=True)` or `move_path` on a parent folder containing protected files.
  - `tools/productivity.py:47-49` (`_memory_path`): accepts any filename via `features.memory_file` without rejecting protected config/token filenames.
- **Affected Components:** `config.py`, `config.example.json`, `security.py`, `admin.py`, `profiles.py`, `server.py`, `platform_os.py`, `tools/productivity.py`.
- **Required Acceptance Tests:**
  - Conservative first-install defaults verified; existing `config.json` never silently overwritten.
  - Unknown tools return `deny`.
  - Both `profiles.py` and Dashboard `read_only` preset block every mutating tool (built-in and external MCP).
  - External MCP tools obey Access Scope checks.
  - All protected config/secret files reject `write_file`/`edit_file`/`delete_path`/`move_path`, including recursive parent folder deletion/move.
- **Verification Limitations:** Static code audit only; `tests/test_guardrails.py` was not run because it mutates live `config.json` and deletes `admin-totp.txt`.

---

### INC-008 — Gemini Web / `WindowsPCAgent` Connection Interruption After Dashboard Restart (2026-12-04)

- **Priority:** `P0`
- **Status:** `OPEN / UNDER INVESTIGATION`
- **Root-Cause Confidence:** `Low–Medium` (**Hypothesis only — NOT confirmed as final root cause**)
- **Symptoms:** Following a Dashboard-triggered restart of Gemini PC Agent on `2026-12-04`, subsequent Gemini Web MCP calls to `WindowsPCAgent` timed out (`DEADLINE_EXCEEDED: 20000ms`), even though local MCP and Tailscale Funnel were healthy and external MCP diagnostic calls succeeded. Connectivity later recovered.
- **Actual Evidence (Observed Logs & Session Telemetry `2026-12-04`):**
  - `logs/actions.log:1424`: last successful Gemini Web tool call before restart at `2026-12-04T12:54:13` (`edit_file`).
  - `logs/actions.log:1425`: Dashboard restart triggered at `2026-12-04T13:03:12` (`admin_control :: action=restart` → `admin.py:1626-1651` → `start.ps1`).
  - `logs/watchdog.log:334-336`: new watchdog and MCP server started at `2026-12-04T13:03:19` on port `8767`, and Admin Dashboard started at `2026-12-04T13:03:21` on `127.0.0.1:8768`.
  - After restart, Gemini Web tool calls to `WindowsPCAgent` timed out (`20000ms` `DEADLINE_EXCEEDED`), and in the subsequent turn `WindowsPCAgent` tools momentarily disappeared from the active connector list.
  - External MCP client diagnostics reported local MCP and Tailscale Funnel healthy, and external `initialize`, `tools/list`, and `tools/call` succeeded.
  - No incoming Gemini Web requests were logged after `13:03:19` prior to external diagnostics.
  - `logs/actions.log:1426`: Gemini Web connectivity subsequently recovered and completed `edit_file` at `2026-12-04T13:19:46`.
  - **Documentation Discrepancy Noted:** `README.md:196` states that `stateless_http: true` (`config.py:45`, `server.py:200, 212`) enables automatic recovery across server restarts without dropping Gemini sessions; `INC-008` occurred while `stateless_http: true` was enabled.
- **Hypothesis (Unproven):** Possible stale connector session or connection pool state on the Gemini Web connector / Tailscale Funnel path after abrupt server restart (`Stop-Process -Force` in `start.ps1:254-264`). **This remains an unverified hypothesis, not a confirmed root cause.**
- **Affected Components:** `admin.py` (`api_control`), `start.ps1`, `watchdog.py`, `server.py` (Streamable HTTP / graceful shutdown), Tailscale Funnel, Gemini Web MCP connector.
- **Required Acceptance Tests:**
  - Controlled restart reproduction in a dedicated non-production test instance with HTTP/TLS/connector request tracing (`BLOCKED — USER APPROVAL REQUIRED` on live instance).
- **Verification Limitations:** Cannot be reproduced against the live `WindowsPCAgent` instance without violating `NO MCP RESTART`.

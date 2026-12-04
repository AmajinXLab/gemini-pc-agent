# Gemini PC Agent — Reliability, Security & Cross-Platform Improvement Plan

**Last Updated:** 2026-12-04
**Repository Baseline:** `main` at `41cfdef` (`VERSION`: `1.4.0`, tag: `v1.4.0`)
**Pending Candidate:** `v1.4.1` (Phase 8 Context Bootstrap hardening — **HELD / NOT RELEASED**)
**Target Platforms:** Windows 10/11 + Linux (X11, Wayland, Headless)
**Priority Axis:** Reliability → Security → Compatibility → Automation

> **Historical Note:** Earlier roadmap drafts targeted `v1.3.0`. That target is historical. The current verified release baseline is `v1.4.0`, and `v1.4.1` (Phase 8 hardening on `tools/context_tools.py` and `tests/test_phase8_context.py`, verified at `77/77 PASS` in isolated mode) remains a local, unreleased candidate.

---

## 1. Objectives & Architectural Principles

Improve **Gemini PC Agent** without changing its core architecture:

**Gemini Web remains the AI brain. Gemini PC Agent remains the local execution, security, and orchestration layer.**

- Preserve the **Gemini Web Custom MCP** architecture (do not migrate primary AI interaction to Gemini API, OpenAI API, or another model).
- **Reliability and security take precedence over adding new features.**
- Changes must be **small, testable, reversible, and documented**.
- Preserve existing user configurations and runtime data; never silently overwrite existing `config.json` files without a migration report and explicit user consent.

Core improvement goals:

1. Eliminate conflicts with existing Tailscale Serve/Funnel services (`INC-001`).
2. Prevent hanging or long-running commands from blocking the MCP server (`INC-002`).
3. Handle Gemini Web request timeouts (~20s gateway window) gracefully via managed background execution (`INC-003`).
4. Improve Gemini Web file-writing compatibility for local URLs without weakening or bypassing upstream security filters (`INC-004`).
5. Establish accurate Windows/Linux feature, identity, capability, and autostart parity (`INC-005`).
6. Strengthen first-install security defaults, tool catalog integrity, configuration file protection, and scheduled task policy enforcement (`INC-006`, `INC-007`).
7. Provide read-only self-diagnostics (`--doctor` / `-Doctor`) and isolated cross-platform regression tests.
8. Investigate post-restart connectivity interruptions cleanly (`INC-008`).

---

## 2. Environment Separation & Mandatory Operational Rules

### 2.1 Environment Boundaries

| Environment | Path | Role | Allowed Operations |
|---|---|---|---|
| **Windows** | `<windows-dev-workspace>` | Primary development workspace (single source of truth) | Development, read-only audits, isolated tests, approved releases |
| **Linux** | `<linux-deploy-dir>` | GitHub release deployment runtime | Deployment from GitHub only; **never** edit source directly |

### 2.2 NO MCP RESTART — Preserve Gemini Web Connectivity

During active sessions connected via Gemini Web (`WindowsPCAgent`):

- **NEVER** restart, stop, disconnect, or reconnect Windows MCP / `WindowsPCAgent`.
- **NEVER** restart PC Agent, Local Admin Dashboard (`admin.py`), Watchdog (`watchdog.py`), or supporting services without explicit user approval.
- **NEVER** run `tailscale serve reset`, `tailscale funnel reset`, or modify live Tailscale mappings without explicit approval.
- **NEVER** execute non-isolated tests against live MCP (`127.0.0.1:8767`) or Admin (`127.0.0.1:8768`) endpoints.
- Any task requiring a service restart, tunnel change, or disruptive test must stop immediately and be marked `BLOCKED — USER APPROVAL REQUIRED`.

### 2.3 Change Control & Baseline Status (2026-12-04)

- **Verified Release Tag:** `v1.4.0` (`41cfdef`).
- **Held Candidate `v1.4.1`:** `tools/context_tools.py` (`+141/-3`) and `tests/test_phase8_context.py` (`77/77 PASS` isolated default suite, zero delta to production files, `logs/actions.log`, and recursive `undo/`). Still **unreleased**.
- **Unrelated Local Changes Preserved (Do Not Include in Releases Without Explicit Approval):** `.gitignore`, `docs/gemini-pc-agent-mobile-light.jpg`, `promo-video/`.
- **Cross-Reference (Obsidian Vault):** `<obsidian-vault>/Projects/Gemini-PC-Agent/Gemini PC Agent - Reliability Security Roadmap.md` and `2026-12-04 - Audit Phase 8 Context Bootstrap (Menuju v1.4.1).md`.

---

## 3. Improvement Roadmap (Phase 0 – Phase 6)

### Phase 0 — Baseline, Security & Change Control

- **Priority:** Critical (`P0`)
- **Addresses:** `INC-007`, `INC-006` (policy foundation)
- **Primary Files:** `config.py`, `config.example.json`, `security.py`, `server.py`, `admin.py`, `profiles.py`, `platform_os.py`, `tools/productivity.py`

**Scope:**

1. **Repository Baseline & Change Control:** Maintain clean baseline verification, dedicated improvement branches (when approved), backup of existing runtime data, and read-only Tailscale inspection prior to changes.
2. **Conservative First-Install Defaults:** Replace permissive first-install defaults (`default_policy: "allow"`, `path_allowlist: []`, `require_approval: false`, `access_scope.mode: "full"`) with a conservative first-install profile while never silently overwriting an existing user's `config.json` (provide a migration report + explicit consent flow).
3. **Default-Deny Unknown Tools & Authoritative Tool Registry:** Unify built-in and external MCP tools under a single security catalog with explicit classifications; unknown/unregistered tools must evaluate to `deny`.
4. **Fix `read_only` & Access Scope Consistency:** Align Dashboard `api_tools_policy_put(preset="read_only")` (`admin.py:770-775`) with `profiles.py:46-55` (`default_policy="deny"` + read-only allowlist), and ensure external MCP tools cannot bypass `security.check_access_scope()`.
5. **Protected Configuration Files:** Block ordinary filesystem tools (`write_file`, `edit_file`, `delete_path`, `move_path`) from mutating `config.json`, `mcp_servers.json`, `tasks.json`, `profiles.json`, `prompts.json`, `AGENT_RULES.md`, `.env`, and token/TOTP files, including directory-level recursive deletes/moves covering protected children and indirect `features.memory_file` redirection.
6. **Scheduled Task Policy Enforcement:** Ensure scheduled task execution validates command denylist, tool policy, access scope, working directory, approval rules, audit logging, and secret sanitization.

**Acceptance Criteria:**

- All registered tools (built-in and external MCP) have an explicit security classification.
- Unknown or unregistered tools evaluate to `deny`.
- The `read_only` profile and Dashboard preset never expose or execute any mutating tool (including external MCP tools).
- All destructive tools obey their configured approval policy.
- External MCP tools cannot bypass local Access Scope checks.
- Sensitive application config and secret files cannot be modified, moved, or deleted via ordinary filesystem tools (including recursive parent directory delete/move).
- Existing user installations are never silently overwritten; a migration report is generated instead.

---

### Phase 1 — Tailscale Port Isolation

- **Priority:** Critical (`P0`)
- **Addresses:** `INC-001`
- **Dependency:** Phase 0
- **Primary Files:** `config.py`, `config.example.json`, `watchdog.py`, `start.sh`, `start.ps1`, `admin.py`, `web/index.html`, `web/app.js`

**Scope:**

1. **Explicit Tunnel Config:** Add `tunnel.https_port` (allowed values: `443`, `8443`, `10000`; default `443` for backward compatibility without assuming availability) and `tunnel.force_overwrite` (default `false`). Add `tunnel.https_port` to `admin.py::RESTART_REQUIRED_PATHS`.
2. **Explicit Tunnel Spawning & Safe Teardown:**
   - Public: `tailscale funnel --bg --https=<https_port> 127.0.0.1:<target_port>`
   - Private: `tailscale serve --bg --https=<https_port> 127.0.0.1:<target_port>`
   - Validate CLI syntax against installed Tailscale version; never use `tailscale serve reset` or `tailscale funnel reset`; remove unconditional `--https=443 off` teardown from `start.ps1` and `start.sh` unless ownership by Gemini PC Agent is positively verified.
3. **Accurate Verification (`tailscale_funnel_configured`):** Rewrite JSON status verification against real Tailscale CLI fixtures to validate exact HTTPS port, backend target (`127.0.0.1:<target_port>`), Serve vs Funnel exposure mode, host/port mapping, and Funnel permission.
4. **Pre-Flight Conflict Detection:** Inspect active Tailscale Serve & Funnel configurations (not just local TCP ports) before applying changes. If port `443` belongs to another service (e.g., OpenCode), preserve it untouched, report the conflict, offer free alternatives (`8443` or `10000`), and require administrator confirmation.
5. **Dashboard Integration & URL Generation:** Surface HTTPS port selector, active exposure mode, detected conflicts, existing vs intended backend mapping, and explicit `force_overwrite` confirmation in Dashboard Settings. Generate `public-url.txt` consistently (omit `:443`, include `:8443` or `:10000`).

**Acceptance Criteria:**

- Existing OpenCode mapping on port `443` remains untouched.
- Existing private Serve mapping is never converted into public Funnel.
- A free `8443` port can be configured and verified accurately.
- A conflicting `8443` port triggers a safe abort without modifying the existing mapping.
- If all permitted ports (`443`, `8443`, `10000`) are occupied, startup fails safely.
- Agent restart does not modify unrelated Tailscale mappings.
- Stop and uninstall only remove configurations positively identified as belonging to Gemini PC Agent.

---

### Phase 2 — Process Supervisor & Non-Blocking Execution

- **Priority:** Critical (`P0`)
- **Addresses:** `INC-002`, `INC-003`, `INC-006`
- **Dependency:** Phase 0
- **Primary Files:** `server.py`, `config.py`, `watchdog.py`, `tools/jobs.py`, `platform_os.py`, `admin.py`, `web/app.js`

**Scope:**

1. **Shared Process Supervisor:** Consolidate `run_command`, `start_job`, `watchdog.py::_exec_scheduled_task()`, and Dashboard template/rerun jobs into a single reusable process-management subsystem.
2. **Async Subprocess & OS Process Tree Management:** Use `asyncio.create_subprocess_exec` with:
   - **Linux:** `start_new_session=True`, process-group termination (`SIGTERM` → grace period → `SIGKILL`).
   - **Windows:** dedicated process group + Windows Job Objects (`KILL_ON_JOB_CLOSE`), with `taskkill /PID /T /F` fallback so descendants never survive parent cancellation.
3. **Output Pipe Deadlock Prevention:** Concurrently drain stdout and stderr, enforce output size bounds, stream long outputs to job-specific log files, support incremental tailing without loading full logs into RAM, and guarantee handle closure on error/cancellation.
4. **Gemini Web Soft Response Timeout:** Add `server.sync_command_soft_timeout` (default `12` seconds, configurable ~10–14s) separated from the hard execution timeout. Launch every command through Process Supervisor; return full output if finished within soft timeout, otherwise return `job_id`, status, and partial output while keeping execution active for `get_job_output(job_id)`.
5. **Standardized Job Lifecycle:** States `queued`, `running`, `succeeded`, `failed`, `timed_out`, `cancelled`; concurrency caps; hard timeouts; job persistence; startup reconciliation/orphan cleanup; log retention.
6. **Scheduled Task Refactor:** Route `watchdog.py::_exec_scheduled_task()` through policy validation, working-directory validation, task authorization/enabled check, approval rules, Process Supervisor, audit logging, and secret redaction.

**Acceptance Criteria:**

1. A 60-second command runs while simultaneous `get_system_info` / health queries remain responsive.
2. Health and information tools never stall during active shell commands.
3. A simulated hanging SFTP command can be cancelled cleanly.
4. Cancellation terminates the entire process tree with zero surviving child processes.
5. A 25-second task with a 12-second soft timeout returns an early response containing a valid `job_id`.
6. The background job continues running and completes normally.
7. `get_job_output()` returns both partial (while running) and final output.
8. Hard execution timeout enforces termination and sets state to `timed_out`.
9. Output stream limits prevent pipe deadlocks and unbounded RAM growth.
10. Scheduled tasks enforce the exact same security rules as MCP command execution.

---

### Phase 3 — Gemini Web File-Writing Compatibility

- **Priority:** High (`P1`)
- **Addresses:** `INC-004`
- **Dependency:** Phase 0
- **Primary Files:** `server.py`, `tools/files_ext.py`, `tools/productivity.py`, `security.py`, `config.py`, `tests/`

**Scope:**

1. **Gateway URL Filtering Investigation:** Document Gemini Web false-positive rejections on local/private URL arguments using harmless fixtures.
2. **Local Template Substitution (No Base64 Bypass):** Introduce allowlisted, non-secret local template placeholders (e.g., `{{GPA_LOCAL_AGENT_URL}}`) via a dedicated `write_template_file` tool (keeping `write_file` unambiguous). Strictly forbid Base64 obfuscation, arbitrary environment-variable expansion, and secret substitution; reject unknown placeholders in strict mode; avoid echoing resolved local URLs unnecessarily; preserve path validation, Access Scope, Undo snapshots, audit logging, and secret redaction.
3. **File Operation Hardening:** Standardize atomic writes (`temp` + `os.replace`) for `write_file` and `edit_file`, define large-file limits, and verify UTF-8, Windows/Linux line endings, binary vs text handling, parent directory creation, append mode, and Undo restoration.

**Acceptance Criteria:**

- Gemini can send a template containing an approved placeholder and produce the intended local file.
- Unknown placeholders are rejected in strict template mode.
- Protected configuration and secret paths remain blocked.
- Undo snapshots accurately restore overwritten files.
- Secret values never leak into MCP responses or audit logs.

---

### Phase 4 — Linux Parity & Multi-Node Support

- **Priority:** High (`P1`)
- **Addresses:** `INC-005`
- **Dependency:** Phase 0–3
- **Primary Files:** `server.py`, `platform_os.py`, `config.py`, `config.example.json`, `admin.py`, `start.sh`, `start.ps1`, `install-autostart.sh` (new), `web/index.html`, `web/app.js`

**Scope:**

1. **Dynamic Node Identity:** Add `server.name` (defaulting by platform/hostname, e.g., `WindowsPCAgent` / `LinuxPCAgent`, or admin-configured custom name) replacing hardcoded `"WindowsPCAgent"` / `"WindowsPCAgentAdmin"`.
2. **Central Platform Capability Registry:** Detect Windows UIA, clipboard, X11, Wayland, headless mode, browser, screenshot backend, and mouse/keyboard support. Enforce identical platform availability in both `list_tools()` and `call_tool()` so Linux/headless nodes never advertise unavailable Windows-only UIA tools.
3. **Linux Autostart Parity & Bug Fixes:** Add CLI `install-autostart.sh`, reconcile existing `platform_os.py` `systemd --user` generation, fix `systemctl --user disable --now` killing the live agent (`platform_os.py:1006`), properly quote `ExecStart`, ensure `watchdog.py` has fresh config/token metadata without relying on stale `logs/runtime.json`, validate user-systemd ordering (do not assume system `tailscaled.service`), and keep `loginctl enable-linger` opt-in.
4. **Dashboard Parity & Multi-Node Clarity:** Remove hardcoded Windows UI strings (`"Windows Autostart"`, `"Drive X:\"`, `"PowerShell command"`, `"Tools (61)"`) and expose node identity, platform, capabilities, version, MCP/tunnel health, and active jobs on `/health`, `/api/status`, and the Dashboard header.

**Acceptance Criteria:**

- Windows retains all currently supported features without regression.
- Linux nodes do not advertise unavailable Windows UIA tools in `list_tools()`.
- Node identity accurately reflects Windows vs Linux (or custom configured name).
- Linux autostart survives logout/reboot when configured, and disabling autostart does not terminate active services or delete application data.
- Dashboard accurately displays platform capabilities and autostart backend state.

---

### Phase 5 — Self-Diagnostic Mode (Doctor)

- **Priority:** Medium (`P2`)
- **Addresses:** Operational observability for `INC-001`..`INC-008`
- **Dependency:** Phase 1–4
- **Primary Files:** `doctor.py` (new read-only module), `start.sh`, `start.ps1`, `watchdog.py`, `admin.py`

**Scope:**

Add strictly read-only CLI diagnostic entry points (`./start.sh --doctor`, `.\start.ps1 -Doctor`) outputting structured `PASS` / `WARN` / `FAIL` checks across 6 categories:

1. **System:** OS version, Python version, `.venv`, dependency health, `VERSION`.
2. **Processes:** MCP server, Admin Dashboard, Watchdog, Process Supervisor, active/stale jobs.
3. **Networking:** Local ports `8767`/`8768`, backend health, Tailscale status, Serve/Funnel status, configured vs actual HTTPS port, port conflicts.
4. **Security:** MCP & Admin token presence (never print values), file ACL/`0600` permissions, config schema validity, active security profile, approval config, protected path checks.
5. **GUI:** Windows interactive session, Linux `DISPLAY`/Wayland, screenshot backend, clipboard availability.
6. **Endpoints:** Local MCP `/health`, Admin `/health`, tunnel connectivity, read-only auth check.

**Non-Destructive Guarantee:** Doctor mode must **never** reset Tailscale, kill processes, alter security profiles, overwrite configuration, or restart services.

---

### Phase 6 — Automated Testing & Release Hardening

- **Priority:** Critical before release (`P0` gate)
- **Addresses:** Regression prevention for all incidents (`INC-001`..`INC-008`)
- **Dependency:** Phase 0–5
- **Primary Files:** `tests/*.py`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `README.md`, `SECURITY.md`

**Scope:**

1. **Isolated Regression Suites:** Build fully isolated (temp-dir + mock) test suites covering Tailscale port isolation (`I1`), Process Supervisor & hanging commands (`I2`), Security defaults/catalog/protected files/scheduler (`I3`), and Linux identity/capabilities/systemd (`I4`).
2. **Legacy Suite Isolation:** Refactor the 8 mutating legacy suites (`test_tools`, `test_guardrails`, `test_phase3`–`test_phase7`) to isolate default runs from live production state, matching `test_phase8_context.py`.
3. **CI Matrix Expansion:** Run `test_phase8_context.py` (isolated default mode) and new regression suites on both `ubuntu-latest` and `windows-latest`, compile all `.py` files (including `agent_brain.py`, `profiles.py`, `tests/*.py`), check `bash -n install.sh`, validate `config.example.json` schema, and add lightweight linting.
4. **Release Gate Procedure:** Enforce CI green, `VERSION == <tag>`, P0 acceptance test pass, and release candidate (`-rc`) verification before tagging stable releases.

---

## 4. Recommended Implementation Order, Dependencies & Risks

| Order | Workstream | Priority | Dependency | Key Technical / Security Risks | Rationale |
|---|---|---|---|---|---|
| **0 (Decision Gate)** | Finalize release decision on held **`v1.4.1`** (Phase 8 hardening) | High | User approval | Keeping `v1.4.1` uncommitted mixes Phase 8 diff with Phase 0 changes | `tools/context_tools.py` & `tests/test_phase8_context.py` already pass `77/77` isolated checks; clean separation before branching/implementing Phase 0 |
| **1** | **Phase 0 — Security Hardening & Catalog Integrity** | **Critical (P0)** | Clean baseline | Breaking existing user workflows if `config.json` defaults change silently | Fixes active P0 privilege-escalation gaps (`config.json`/`tasks.json` writable, external MCP Scope bypass, Dashboard `read_only` bug, `INC-007`) before adding features |
| **2** | **Phase 1 — Tailscale Port Isolation** | **Critical (P0)** | Phase 0 | Risk of disrupting live Tailscale Funnel if tested live (`BLOCKED` without approval) | Eliminates `INC-001` (OpenCode port 443 hijack & destructive `--https=443 off` teardown) using fixture-driven parser tests first |
| **3** | **Phase 2 — Process Supervisor & Non-Blocking Execution** | **Critical (P0)** | Phase 0 | Windows Job Object handle lifecycle & async stream cleanup bugs | Resolves `INC-002`, `INC-003`, and `INC-006` (scheduler policy bypass) in one unified subsystem |
| **4** | **Phase 3 — Gemini Web File-Writing Compatibility** | High (P1) | Phase 0 | Template injection if allowlist is too broad; non-atomic write regressions | Resolves `INC-004` safely without Base64 obfuscation and upgrades `write_file`/`edit_file` to atomic writes |
| **5** | **Phase 4 — Linux Parity & Multi-Node** | High (P1) | Phase 0–3 | Linux `disable --now` live-service kill; user-systemd ordering variations | Resolves `INC-005` cleanly after core security, tunnel, and process subsystems stabilize |
| **6** | **Phase 5 — Self-Diagnostic Mode (`--doctor`)** | Medium (P2) | Phase 1–4 | Accidental side effects if diagnostic calls trigger screenshots or mutations | Depends on Phase 1 Tailscale parser, Phase 2 Process Supervisor, and Phase 4 capability registry |
| **7** | **Phase 6 — Automated Regression Suite, CI & Release** | **Critical** | Phase 0–5 | Non-isolated legacy tests mutating active user state | Locks in regression protection across Windows + Linux CI before major release |

*Parallel Investigation Track:* **`INC-008`** remains `OPEN / UNDER INVESTIGATION`. Any active reproduction involving MCP/Dashboard restart is strictly `BLOCKED — USER APPROVAL REQUIRED` and must be performed outside active Gemini Web sessions.

---

## 5. Related Documentation

- `docs/INCIDENT_LOG.md` — Verified incident register (`INC-001` through `INC-008`).
- `docs/IMPLEMENTATION_INVENTORY.md` — Line-level source reconciliation, P0 findings, cross-platform gaps, and test safety inventory.
- `SECURITY.md` — Security guidelines for end users.
- Obsidian Master Roadmap: `<obsidian-vault>/Projects/Gemini-PC-Agent/Gemini PC Agent - Reliability Security Roadmap.md`

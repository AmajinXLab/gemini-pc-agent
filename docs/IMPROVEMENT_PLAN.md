# Gemini PC Agent — Reliability, Security & Cross-Platform Improvement Plan

**Last Updated:** 2026-12-04
**Repository Baseline:** `main` at `41cfdef` (`VERSION`: `1.4.0`, tag: `v1.4.0`)
**Pending Candidate:** `v1.4.1` (Phase 8 Context Bootstrap hardening — **HELD / NOT RELEASED**)
**Target Platforms:** Windows 10/11 + Linux (X11, Wayland, Headless)
**Priority Axis:** Reliability → Security → Compatibility → Automation

> **Historical Note:** Earlier roadmap drafts targeted `v1.3.0`. That target is historical. The current verified release baseline is `v1.4.0`, and `v1.4.1` (Phase 8 hardening on `tools/context_tools.py` and `tests/test_phase8_context.py`, verified at `77/77 PASS` in isolated mode) remains a local, unreleased candidate.
>
> **Public Documentation Scope:** This repository document captures architecture, improvement phases, priorities, acceptance criteria, and open status. Line-level security audit evidence and internal diagnostic traces are maintained separately in private project documentation.

---

## 1. Objectives & Architectural Principles

Improve **Gemini PC Agent** without changing its core architecture:

**Gemini Web remains the AI brain. Gemini PC Agent remains the local execution, security, and orchestration layer.**

- Preserve the **Gemini Web Custom MCP** architecture (do not migrate primary AI interaction to Gemini API, OpenAI API, or another model).
- **Reliability and security take precedence over adding new features.**
- Apply **least-privilege** principles across defaults, tool policies, file access, and automation paths.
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
- **NEVER** restart PC Agent, Local Admin Dashboard, Watchdog, or supporting services without explicit user approval.
- **NEVER** run `tailscale serve reset`, `tailscale funnel reset`, or modify live Tailscale mappings without explicit approval.
- **NEVER** execute non-isolated tests against live MCP or Admin Dashboard endpoints.
- Any task requiring a service restart, tunnel change, or disruptive test must stop immediately and be marked `BLOCKED — USER APPROVAL REQUIRED`.

### 2.3 Change Control & Baseline Status (2026-12-04)

- **Verified Release Tag:** `v1.4.0` (`41cfdef`).
- **Held Candidate `v1.4.1`:** Phase 8 hardening (`tools/context_tools.py` and `tests/test_phase8_context.py`, `77/77 PASS` isolated default suite with zero production runtime delta). Still **held / unreleased**.
- **Unrelated Local Changes:** Preserved outside release scope until explicitly reviewed.
- **Security Status Notice:** Open `P0` security hardening items identified in the 2026-12-04 static audit remain **unfixed** until their corresponding phases are implemented and pass acceptance tests.

---

## 3. Improvement Roadmap (Phase 0 – Phase 6)

### Phase 0 — Baseline, Security & Change Control

- **Priority:** Critical (`P0`)
- **Addresses:** `INC-007`, `INC-006` (policy foundation)
- **Primary Components:** Configuration loader & defaults, security policy & Access Scope engines, MCP server dispatch, Admin Dashboard policy controls, profile manager, platform defaults, productivity/file tools

**Scope:**

1. **Repository Baseline & Change Control:** Maintain clean baseline verification, dedicated improvement branches (when approved), backup of existing runtime data, and read-only Tailscale inspection prior to changes.
2. **Conservative First-Install Defaults (Least Privilege):** Replace overly permissive first-install settings with a conservative security profile requiring explicit authorization for high-impact operations. Preserve full **backward compatibility** by never silently overwriting an existing user's configuration; instead provide a migration report and require explicit user consent before changing an existing security profile.
3. **Default-Deny Unknown Tools & Authoritative Tool Registry:** Consolidate built-in and external MCP tools under one authoritative registry with explicit security classifications so unregistered or unknown tools fail closed (`deny`).
4. **Consistent Read-Only & Access Scope Enforcement:** Ensure read-only profiles and Dashboard presets enforce uniform deny-by-default rules across all tools, and ensure external MCP tools obey local Access Scope restrictions consistently with built-in tools.
5. **Protected Application Configuration & Sensitive Files:** Prevent ordinary filesystem tools from modifying, moving, or deleting sensitive application configuration, automation, secret, and authentication files (including indirect or directory-level operations), restricting configuration changes to authenticated administrative workflows.
6. **Scheduled Task Policy Alignment:** Establish unified policy validation, working-directory enforcement, approval rules, audit logging, and output sanitization for local scheduled tasks.

**Acceptance Criteria:**

- All registered tools (built-in and external MCP) have an explicit security classification.
- Unknown or unregistered tools evaluate to `deny`.
- The `read_only` profile and Dashboard preset never expose or execute any mutating tool (including external MCP tools).
- All destructive tools obey their configured approval policy.
- External MCP tools cannot bypass local Access Scope checks.
- Sensitive application configuration and secret files cannot be modified, moved, or deleted via ordinary filesystem tools.
- Existing user installations are never silently overwritten; a migration report is generated instead.

---

### Phase 1 — Tailscale Port Isolation

- **Priority:** Critical (`P0`)
- **Addresses:** `INC-001`
- **Dependency:** Phase 0
- **Primary Components:** Configuration loader & defaults, Watchdog tunnel manager, Windows/Linux startup & shutdown scripts, Admin Dashboard Settings UI & API

**Scope:**

1. **Explicit Tunnel Config:** Add `tunnel.https_port` (allowed values: `443`, `8443`, `10000`; default `443` for backward compatibility without assuming availability) and `tunnel.force_overwrite` (default `false`), with restart-required change tracking in the Dashboard.
2. **Explicit Tunnel Spawning & Safe Teardown:**
   - Public: `tailscale funnel --bg --https=<https_port> 127.0.0.1:<target_port>`
   - Private: `tailscale serve --bg --https=<https_port> 127.0.0.1:<target_port>`
   - Validate CLI syntax against the installed Tailscale version; never run `tailscale serve reset` or `tailscale funnel reset` during routine lifecycle operations; only tear down tunnel mappings positively identified as belonging to Gemini PC Agent.
3. **Accurate Tunnel Status Verification:** Rewrite Tailscale status verification against tested JSON fixtures to confirm exact HTTPS port, backend target (`127.0.0.1:<target_port>`), Serve vs Funnel mode, host/port mapping, and Funnel permission.
4. **Pre-Flight Conflict Detection:** Inspect active Tailscale Serve and Funnel configurations (not just local TCP listeners) before applying changes. If port `443` belongs to another service (e.g., OpenCode), leave it untouched, report the conflict, offer confirmed free alternatives (`8443` or `10000`), and require administrator confirmation.
5. **Dashboard Integration & URL Generation:** Expose HTTPS port selection, active exposure mode, detected conflicts, existing vs intended backend mapping, and explicit `force_overwrite` confirmation in Settings. Generate `public-url.txt` consistently (omit `:443`, include `:8443` or `:10000`).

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
- **Primary Components:** Shared Process Supervisor (new), MCP server command runner, background job manager, Watchdog scheduler, OS process helpers, Admin Dashboard Jobs/Tasks views

**Scope:**

1. **Shared Process Supervisor:** Consolidate `run_command`, `start_job`, local scheduled tasks, and Dashboard command jobs into one reusable process-management subsystem.
2. **Async Subprocess & OS Process Tree Management:** Prefer `asyncio.create_subprocess_exec` with platform-specific process-tree control:
   - **Linux:** `start_new_session=True`, process-group termination (`SIGTERM` → grace period → `SIGKILL`).
   - **Windows:** dedicated process group + Windows Job Objects (`KILL_ON_JOB_CLOSE`), with process-tree termination fallback so child processes cannot survive parent cancellation.
3. **Output Pipe Deadlock Prevention:** Concurrently drain stdout and stderr, enforce output size bounds, stream long outputs to job-specific log files, support incremental tailing without unbounded memory growth, and close handles cleanly on completion or cancellation.
4. **Gemini Web Soft Response Timeout:** Add `server.sync_command_soft_timeout` (default `12` seconds, configurable ~10–14s) distinct from the hard execution timeout. Launch commands under Process Supervisor; return full output if completed within the soft window, or return `job_id`, status, and partial output while execution continues for monitoring via `get_job_output(job_id)`.
5. **Standardized Job Lifecycle:** Consistent states (`queued`, `running`, `succeeded`, `failed`, `timed_out`, `cancelled`), concurrency caps, hard timeout enforcement, job persistence, startup orphan reconciliation, and output retention.
6. **Scheduled Task Integration:** Route local scheduled task execution through the Process Supervisor with full command policy, working directory, authorization, enabled-state, approval, audit logging, and secret redaction enforcement.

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
- **Primary Components:** MCP filesystem tools, security policy layer, configuration loader, isolated test suite

**Scope:**

1. **Gateway URL Filtering Investigation:** Record Gemini Web gateway false-positive filtering behavior on local/private URLs using harmless fixtures.
2. **Local Template Substitution (No Base64 Bypass):** Introduce explicitly allowlisted, non-secret local placeholders (e.g., `{{GPA_LOCAL_AGENT_URL}}`) via a dedicated `write_template_file` tool (keeping `write_file` unambiguous). Strictly prohibit Base64 obfuscation, arbitrary environment-variable expansion, and secret substitution; reject unknown placeholders in strict mode; avoid echoing resolved local URLs unnecessarily; preserve path validation, Access Scope, Undo snapshots, audit logging, and secret redaction.
3. **File Operation Hardening:** Standardize atomic file writes (`temp` + `os.replace`) across file-writing tools, enforce large-file limits, and verify UTF-8, Windows/Linux line endings, binary vs text handling, parent directory creation, append behavior, and Undo restoration.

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
- **Primary Components:** MCP server, OS abstraction layer, configuration loader, Admin Dashboard backend & frontend, startup & Linux autostart installer scripts

**Scope:**

1. **Dynamic Node Identity:** Add configurable `server.name` (defaulting by platform/hostname, e.g., `WindowsPCAgent` / `LinuxPCAgent`) to replace hardcoded Windows service names.
2. **Central Platform Capability Registry:** Detect Windows UIA, clipboard, Linux X11, Linux Wayland, headless Linux, browser, screenshot backend, and mouse/keyboard capabilities. Enforce identical availability checks in both dynamic tool listing and tool execution so unavailable platform tools are not advertised.
3. **Linux Autostart Parity:** Reconcile existing user-systemd autostart support with a dedicated CLI installer (`install-autostart.sh`), ensure disabling autostart does not terminate active services, ensure clean boot-time configuration loading and properly quoted unit paths, validate user-systemd ordering without assuming system-level `tailscaled.service`, and keep `loginctl enable-linger` an explicit administrator choice.
4. **Dashboard Parity & Multi-Node Clarity:** Replace platform-specific UI copy with OS-aware labels and expose node identity, platform, capabilities, version, MCP/tunnel health, and active jobs in health/status endpoints and Dashboard views.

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
- **Primary Components:** Read-only diagnostics module (new), Windows/Linux startup scripts, Watchdog, Admin Dashboard

**Scope:**

Add strictly read-only CLI diagnostic entry points (`./start.sh --doctor`, `.\start.ps1 -Doctor`) outputting structured `PASS` / `WARN` / `FAIL` checks across 6 categories:

1. **System:** OS version, Python version, `.venv`, dependency health, `VERSION`.
2. **Processes:** MCP server, Admin Dashboard, Watchdog, Process Supervisor, active/stale jobs.
3. **Networking:** Local ports `8767`/`8768`, backend health, Tailscale status, Serve/Funnel status, configured vs actual HTTPS port, port conflicts.
4. **Security:** MCP & Admin token presence (never print values), file permissions (`ACL` / `0600`), configuration schema validity, active security profile, approval configuration, protected path checks.
5. **GUI:** Windows interactive session, Linux `DISPLAY`/Wayland, screenshot backend, clipboard availability.
6. **Endpoints:** Local MCP `/health`, Admin `/health`, tunnel connectivity, read-only authentication health.

**Non-Destructive Guarantee:** Doctor mode must **never** reset Tailscale, kill processes, alter security profiles, overwrite configuration, or restart services.

---

### Phase 6 — Automated Testing & Release Hardening

- **Priority:** Critical before release (`P0` gate)
- **Addresses:** Regression prevention for all incidents (`INC-001`..`INC-008`)
- **Dependency:** Phase 0–5
- **Primary Components:** Test suites (`tests/`), GitHub Actions CI & Release workflows (`.github/workflows/`), release documentation

**Scope:**

1. **Isolated Regression Suites:** Build fully isolated (temp-dir + mock) test suites covering Tailscale port isolation (`I1`), Process Supervisor & hanging commands (`I2`), Security defaults/catalog/protected files/scheduler (`I3`), and Linux identity/capabilities/systemd (`I4`).
2. **Legacy Suite Isolation:** Refactor the 8 mutating legacy test suites to isolate default runs from live production state, matching `test_phase8_context.py`.
3. **CI Matrix Expansion:** Run isolated suites (including `test_phase8_context.py` default mode) on both `ubuntu-latest` and `windows-latest`, compile all Python modules, validate all shell scripts (including `install.sh`), validate `config.example.json` schema, and add lightweight linting.
4. **Release Gate Procedure:** Enforce CI green, `VERSION == <tag>`, P0 acceptance test pass, and release candidate (`-rc`) verification before tagging stable releases.

---

## 4. Recommended Implementation Order, Dependencies & Risks

| Order | Workstream | Priority | Dependency | Key Technical / Security Risks | Rationale |
|---|---|---|---|---|---|
| **0 (Decision Gate)** | Finalize release decision on held **`v1.4.1`** (Phase 8 hardening) | High | User approval | Keeping `v1.4.1` uncommitted mixes Phase 8 diff with Phase 0 changes | Phase 8 hardening already passes `77/77` isolated checks; clean separation before branching/implementing Phase 0 |
| **1** | **Phase 0 — Security Hardening & Catalog Integrity** | **Critical (P0)** | Clean baseline | Breaking existing user workflows if `config.json` defaults change silently | Addresses open `P0` least-privilege, configuration protection, tool-catalog consistency, and external tool scoping gaps (`INC-007`, `INC-006`) before adding features |
| **2** | **Phase 1 — Tailscale Port Isolation** | **Critical (P0)** | Phase 0 | Risk of disrupting live Tailscale Funnel if tested live (`BLOCKED` without approval) | Eliminates `INC-001` (port `443` service conflicts and unintended tunnel teardown) using fixture-driven parser tests first |
| **3** | **Phase 2 — Process Supervisor & Non-Blocking Execution** | **Critical (P0)** | Phase 0 | Windows Job Object handle lifecycle & async stream cleanup bugs | Resolves `INC-002`, `INC-003`, and `INC-006` (scheduler execution alignment) in one unified subsystem |
| **4** | **Phase 3 — Gemini Web File-Writing Compatibility** | High (P1) | Phase 0 | Template injection if allowlist is too broad; non-atomic write regressions | Resolves `INC-004` safely without Base64 obfuscation and upgrades file writes to atomic operations |
| **5** | **Phase 4 — Linux Parity & Multi-Node** | High (P1) | Phase 0–3 | Disruptive Linux autostart toggle; user-systemd ordering variations | Resolves `INC-005` cleanly after core security, tunnel, and process subsystems stabilize |
| **6** | **Phase 5 — Self-Diagnostic Mode (`--doctor`)** | Medium (P2) | Phase 1–4 | Accidental side effects if diagnostic checks trigger screenshots or mutations | Depends on Phase 1 Tailscale parser, Phase 2 Process Supervisor, and Phase 4 capability registry |
| **7** | **Phase 6 — Automated Regression Suite, CI & Release** | **Critical** | Phase 0–5 | Non-isolated legacy tests mutating active user state | Locks in regression protection across Windows + Linux CI before major release |

*Parallel Investigation Track:* **`INC-008`** remains `OPEN / UNDER INVESTIGATION`. Any active reproduction involving MCP/Dashboard restart is strictly `BLOCKED — USER APPROVAL REQUIRED` and must be performed outside active Gemini Web sessions.

---

## 5. Related Documentation & Follow-Up Sync

- `docs/INCIDENT_LOG.md` — Public incident register (`INC-001` through `INC-008`).
- `docs/IMPLEMENTATION_INVENTORY.md` — Component-level implementation status, gaps, cross-platform matrix, and test safety inventory.
- `SECURITY.md` — Security guidelines for end users *(recommended for separate follow-up sync once Phase 0 & Linux parity work progresses)*.
- `README.md` & `docs/ROADMAP.md` — Existing user/historical docs *(recommended for separate follow-up sync to add legacy test safety warnings, reconcile historical milestones, and align restart-recovery notes with `INC-008`)*.
- Internal technical audit notes (exact line references, call-path traces, and investigation logs) are maintained privately outside this public repository.

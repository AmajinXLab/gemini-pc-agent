# Gemini PC Agent — Incident Register

**Last Updated:** 2026-12-04
**Audit Baseline:** `main` at `41cfdef` (`VERSION`: `1.4.0`, tag: `v1.4.0`; held candidate `v1.4.1` unreleased)
**Policy:** An incident is **never** marked `RESOLVED` or `VERIFIED FIXED` merely because code was analyzed or changed. Resolution requires implementing the fix and passing its acceptance criteria.

> **Public Redaction Notice:** This public register records incident symptoms, impact, priorities, statuses, root-cause confidence, and acceptance criteria. Detailed line numbers, internal call paths, and private runtime logs are maintained separately in internal project documentation.

---

## Summary Table

| ID | Incident Title | Priority | Root-Cause Confidence | Status | Roadmap Phase |
|---|---|---|---|---|---|
| `INC-001` | Tailscale HTTPS port conflict with OpenCode | **P0** | High (confirmed by static audit) | `OPEN` | Phase 1 |
| `INC-002` | MCP server becomes unresponsive during hanging SFTP command | **P0** | Medium–High (confirmed in static audit; event-loop profiling pending) | `OPEN` | Phase 2 |
| `INC-003` | Gemini Web request timeout around 20 seconds | **P0** | High (empirical ~20s window + missing soft timeout) | `OPEN` | Phase 2 |
| `INC-004` | Gemini Web blocks file-writing arguments containing local URLs | **P1** | Medium (observed gateway behavior; no local template mechanism yet) | `OPEN` | Phase 3 |
| `INC-005` | Linux/Windows feature, identity, capability, and installer differences | **P1** | High (confirmed by repository static audit) | `OPEN` | Phase 4 |
| `INC-006` | Scheduler executes commands outside the normal MCP tool policy pipeline | **P0** | High (confirmed by static audit) | `OPEN` | Phase 0 / Phase 2 |
| `INC-007` | Security defaults and policy/configuration protections require least-privilege hardening | **P0** | High (confirmed by static audit) | `OPEN` | Phase 0 |
| `INC-008` | Gemini Web / `WindowsPCAgent` connection interruption after Dashboard restart (2026-12-04) | **P0** | Low–Medium (**Hypothesis only** — root cause not proven) | `OPEN / UNDER INVESTIGATION` | Investigation / Operational Reliability |

---

## Detailed Incident Records

### INC-001 — Tailscale HTTPS Port Conflict with OpenCode

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (reproduced by user; confirmed via static repository audit on 2026-12-04)
- **Symptoms:** Starting, restarting, or stopping Gemini PC Agent can overwrite or tear down Tailscale Serve/Funnel mappings on HTTPS port `443` owned by unrelated local services (such as OpenCode), or misidentify an unrelated service's Tailscale mapping as belonging to Gemini PC Agent.
- **Impact:** Breaks co-located services sharing the host's Tailscale HTTPS endpoint and can produce inconsistent public MCP URLs when alternate HTTPS ports (`8443`, `10000`) are needed.
- **Audit Summary:** Static review confirmed that tunnel configuration lacks explicit HTTPS port selection and conflict-overwrite guards, tunnel status verification does not strictly validate port/backend/mode ownership, and startup/shutdown scripts lack ownership checks before modifying port `443` mappings or generating `public-url.txt`.
- **Affected Components:** Configuration loader & defaults, Watchdog tunnel management, Windows/Linux startup & shutdown scripts, Admin Dashboard Settings UI & API.
- **Required Acceptance Criteria:**
  - Existing OpenCode mapping on port `443` remains intact across start, restart, and stop.
  - Existing private Serve mapping is never converted to public Funnel.
  - A free `8443` port configures cleanly and produces a matching `public-url.txt` including `:8443`.
  - A conflicting `8443` port triggers a safe abort; if all permitted ports are occupied, startup fails safely.
  - Stop and uninstall remove only configurations positively identified as belonging to Gemini PC Agent.
- **Verification Limitations:** Live Tailscale CLI mutations were intentionally skipped to preserve the active Gemini Web Tailscale Funnel (`NO MCP RESTART`).

---

### INC-002 — MCP Server Unresponsive During Hanging SFTP Command

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `Medium–High` (blocking execution & incomplete process-tree teardown confirmed by static audit; event-loop threading behavior under FastMCP requires controlled profiling)
- **Symptoms:** Executing a hanging command (such as an interactive or stalled `sftp` session) through `run_command` can stall MCP responsiveness, and descendant child processes may survive timeout or keep output pipes open.
- **Impact:** Interrupts active Gemini Web sessions, blocks follow-up diagnostic tool calls, and risks leaving orphaned background child processes consuming resources.
- **Audit Summary:** Static review confirmed that command execution is split across separate synchronous and background paths without a unified Process Supervisor, lacks Windows Job Object process-tree guarantees (`KILL_ON_JOB_CLOSE`), lacks graceful `SIGTERM` → `SIGKILL` escalation on Linux, buffers synchronous output in memory, and lacks hard timeout/orphan reconciliation on background jobs.
- **Affected Components:** MCP server command execution, background job manager, OS process management helpers, Watchdog, configuration loader.
- **Required Acceptance Criteria:**
  - A 60-second command runs concurrently while `get_system_info` and `/health` queries remain immediately responsive.
  - A simulated hanging SFTP-like process tree is cleanly terminated on cancellation or hard timeout with zero surviving child processes.
- **Verification Limitations:** Live hang profiling against the active MCP server is `BLOCKED — USER APPROVAL REQUIRED`.

---

### INC-003 — Gemini Web Request Timeout Around 20 Seconds

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (empirical ~20s gateway timeout observed; absence of soft response timeout confirmed by static audit)
- **Symptoms:** Synchronous MCP tool calls taking longer than approximately 20 seconds hit Gemini Web's client/gateway request deadline (`DEADLINE_EXCEEDED`), failing the turn even when the local task is progressing normally.
- **Impact:** Long-running builds, transfers, or scripts fail to report results back to Gemini Web reliably and force manual retries or ad-hoc polling.
- **Audit Summary:** Static review confirmed there is no configurable soft response timeout (`server.sync_command_soft_timeout`) separating client response latency from hard process execution limits, nor automatic handoff from `run_command` to a trackable `job_id`.
- **Affected Components:** MCP server command runner, configuration defaults, background job manager.
- **Required Acceptance Criteria:**
  - A 25-second command with a 12-second soft timeout returns early (<20s) with a valid `job_id`, status, and partial output.
  - The background job continues running to completion, and `get_job_output(job_id)` returns both partial and final output.
- **Verification Limitations:** Upstream gateway timeout thresholds cannot be altered locally; mitigation relies on returning managed job references within the safe response window.

---

### INC-004 — Gemini Web Blocks File-Writing Arguments Containing Local URLs

- **Priority:** `P1`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `Medium` (observed by user at Gemini Web gateway; absence of local template placeholder substitution confirmed by static audit)
- **Symptoms:** File-writing tool calls from Gemini Web whose content arguments contain local or private network URLs (such as `localhost` or private Tailscale addresses) can be rejected by upstream Gemini Web URL/safety filters.
- **Impact:** Prevents writing local service configs or documentation referencing local endpoints directly from Gemini Web without manual workarounds.
- **Audit Summary:** Static review confirmed that file-writing tools do not currently provide an allowlisted local template placeholder mechanism (existing template substitution applies only to Dashboard shell command templates). Additionally, core file-writing tools still use non-atomic writes.
- **Affected Components:** MCP filesystem tools, security policy layer, configuration loader, isolated test suite.
- **Required Acceptance Criteria:**
  - Gemini can submit an approved, non-secret placeholder (e.g., `{{GPA_LOCAL_AGENT_URL}}`) that resolves locally without using Base64 obfuscation.
  - Unknown placeholders are rejected in strict template mode.
  - Protected paths, Access Scope, Undo snapshots, audit logging, and secret redaction remain fully enforced.
- **Verification Limitations:** Live gateway filter reproduction requires harmless fixtures sent via Gemini Web; no live mutation test was run during audit.

---

### INC-005 — Linux/Windows Feature, Identity, Capability, and Installer Differences

- **Priority:** `P1`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed via static audit of repository source on 2026-12-04)
- **Symptoms:** Cross-platform behavior diverges between Windows and Linux across advertised server identity, platform-specific tool visibility, Linux autostart management, status probing, and Dashboard UI labels.
- **Impact:** Multi-node Windows + Linux environments display misleading Windows identities/labels on Linux hosts, advertise Windows-only UIA tools on Linux/headless systems, and risk disrupting active Linux services when toggling autostart off.
- **Audit Summary:** Static review of the Windows development repository confirmed hardcoded Windows service identities, lack of capability-based filtering in dynamic tool discovery, absence of a standalone Linux CLI autostart installer (`install-autostart.sh`), a disruptive Linux autostart disable flow, direct watchdog execution in the generated user-systemd unit without refreshing startup runtime metadata, status/URL port-handling differences in Linux startup scripts, and Windows-specific Dashboard copy.
- **Affected Components:** MCP server, OS abstraction layer, Admin Dashboard backend & frontend, configuration loader, Windows/Linux startup and installer scripts, end-user documentation.
- **Required Acceptance Criteria:**
  - Windows retains all supported features without regression.
  - Linux reports an accurate node identity (or configured `server.name`) and hides unavailable Windows UIA tools in `list_tools()`.
  - Linux autostart persists across logout/reboot when enabled, and disabling autostart neither terminates active services nor deletes user data.
  - Dashboard accurately renders platform identity, capabilities, and autostart backend state.
- **Verification Limitations:** Audit is based strictly on repository source in `<windows-dev-workspace>`; the live Linux deployment at `<linux-deploy-dir>` (currently on `v1.4.0`) was not modified or tested.

---

### INC-006 — Scheduler Executes Commands Outside the Normal MCP Tool Policy Pipeline

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed by static audit on 2026-12-04)
- **Symptoms:** Local scheduled tasks executed by the background Watchdog run through a separate command execution path that does not enforce the standard MCP security policy pipeline.
- **Impact:** Scheduled tasks bypass runtime command policy checks, Access Scope validation, approval workflows, standard audit logging, and output secret sanitization, weakening enforcement consistency across execution channels.
- **Audit Summary:** Static review confirmed that scheduled task execution does not share the MCP policy evaluation and supervision pipeline and persists task output without redaction. Full code-level evidence and remediation steps are recorded in private internal audit notes.
- **Affected Components:** Watchdog scheduler, Admin Dashboard task management endpoints, background job manager, security policy engine.
- **Required Acceptance Criteria:**
  - Scheduled task execution routes through the shared Process Supervisor and enforces the same command policy, working directory/Access Scope validation, approval rules, audit logging, and secret redaction as MCP tool calls.
  - Scheduled task storage is protected against unauthorized modification by ordinary filesystem tools.
- **Verification Limitations:** Confirmed via static source audit only; no live runtime mutation or active exploitation was performed.

---

### INC-007 — Security Defaults and Policy/Configuration Protections Require Least-Privilege Hardening

- **Priority:** `P0`
- **Status:** `OPEN`
- **Root-Cause Confidence:** `High` (confirmed by static audit on 2026-12-04)
- **Symptoms:** First-install defaults grant broad local access without approval, and policy/filesystem enforcement exhibits open `P0` hardening gaps across unregistered tools, read-only presets, external MCP tools, and sensitive configuration files.
- **Impact:** Fresh installations do not default to least-privilege operation, and inconsistencies across tool classification, read-only policy presets, Access Scope coverage, and configuration file protection leave critical security boundaries incomplete until Phase 0 hardening is implemented and verified.
- **Audit Summary:** Static source review confirmed four open `P0` hardening areas requiring Phase 0 remediation: (1) overly permissive first-install security defaults, (2) inconsistent fail-closed handling for unknown tools and read-only presets across profile/Dashboard controls, (3) incomplete Access Scope enforcement for external MCP tools, and (4) insufficient protection of application configuration and sensitive files against ordinary filesystem operations. Detailed technical traces and remediation designs are maintained in private internal documentation.
- **Affected Components:** Configuration defaults & schema, security policy engine, Access Scope engine, Admin Dashboard policy controls, profile manager, MCP server dispatch, filesystem tools.
- **Required Acceptance Criteria:**
  - Conservative first-install security defaults are enforced for new installations while existing user configurations are never silently overwritten (migration report + explicit consent required).
  - Unknown or unregistered tools fail closed (`deny`).
  - Both profile-based and Dashboard `read_only` modes block every mutating tool (built-in and external MCP).
  - External MCP tools obey local Access Scope checks.
  - Application configuration and sensitive/secret files cannot be modified, moved, or deleted via ordinary filesystem tools.
- **Verification Limitations:** Confirmed via static source audit only; no live exploitation was performed, and legacy security integration tests were not run because they mutate active runtime configuration.

---

### INC-008 — Gemini Web / `WindowsPCAgent` Connection Interruption After Dashboard Restart (2026-12-04)

- **Priority:** `P0`
- **Status:** `OPEN / UNDER INVESTIGATION`
- **Root-Cause Confidence:** `Low–Medium` (**Hypothesis only — NOT confirmed as final root cause**)
- **Symptoms:** Following a Dashboard-triggered restart of Gemini PC Agent on `2026-12-04`, subsequent Gemini Web MCP tool calls timed out (`DEADLINE_EXCEEDED`, ~20s) and `WindowsPCAgent` tools momentarily disappeared from the active Gemini Web session, even though local MCP and Tailscale Funnel were healthy and external MCP client diagnostics succeeded. Connectivity later recovered.
- **Impact:** Disrupts active Gemini Web workflows after administrative restarts despite local services coming back online quickly, reinforcing the operational `NO MCP RESTART` rule during active sessions.
- **Audit Summary:** Observed session telemetry on `2026-12-04` showed normal tool execution prior to a Dashboard-initiated restart, successful local service startup seconds later, subsequent Gemini Web tool timeouts with no incoming Gemini Web requests logged prior to external MCP client diagnostics succeeding (`initialize`, `tools/list`, `tools/call`), followed by eventual recovery. Existing user documentation (`README.md`) describes `stateless_http` as enabling seamless restart recovery; that discrepancy remains flagged for investigation.
- **Hypothesis (Unproven):** Possible stale connector session or connection-pool state between the Gemini Web MCP connector and the remote tunnel endpoint following an abrupt server restart. **This remains an unverified hypothesis and must not be treated as a proven root cause.**
- **Affected Components:** Admin Dashboard control actions, Windows startup/restart scripts, Watchdog, MCP server HTTP lifecycle, Tailscale Funnel, Gemini Web MCP connector.
- **Required Acceptance Criteria:**
  - Controlled restart reproduction in a dedicated non-production instance with request/transport tracing to establish verified root cause and reliable recovery behavior (`BLOCKED — USER APPROVAL REQUIRED` on live instance).
- **Verification Limitations:** Cannot be reproduced against the live `WindowsPCAgent` instance without violating `NO MCP RESTART`. Detailed session log excerpts are retained privately in internal documentation.

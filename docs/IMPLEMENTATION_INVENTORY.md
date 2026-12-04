# Gemini PC Agent — Implementation Inventory

**Audit Date:** 2026-12-04
**Source of Truth Audited:** `<windows-dev-workspace>` (`main` at `41cfdef`, `VERSION`: `1.4.0`, tag: `v1.4.0`)
**Held Candidate Local Changes:** Phase 8 hardening (`tools/context_tools.py` & `tests/test_phase8_context.py`, **HELD / UNRELEASED**, verified `77/77 PASS` isolated)
**Linux Runtime (`<linux-deploy-dir>`):** Untouched (remains at `v1.4.0`); all Linux findings below are derived from static repository source inspection.

---

## Status Classification Legend

| Status | Meaning |
|---|---|
| `EXISTS` | Feature is implemented and verified present in source |
| `PARTIAL` | Partially implemented; does not satisfy all roadmap requirements |
| `MISSING` | No implementation found in current source |
| `NEEDS INVESTIGATION` | Insufficient evidence without controlled runtime profiling/testing |
| `VERIFIED FIXED` | Fixed and backed by passing acceptance tests (never used on static code inspection alone) |

> **Public Documentation & Evidence Rule:** Unless an isolated test execution is explicitly recorded as passing (`tests/test_phase8_context.py` default mode), all findings reflect **static read-only source inspection** conducted on **2026-12-04**. Open `P0` security weaknesses remain **unfixed**. Line-level references and internal bypass traces are redacted from this public inventory and maintained separately in private project documentation.

---

## 1. Phase Implementation Matrix (Phase 0 – Phase 6)

### Phase 0 — Baseline, Security & Change Control

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P0-01` | Conservative first-install security defaults | `P0` | `MISSING` | Configuration loader & example config | First-install defaults currently grant broad access without approval (`INC-007`). | `tests/test_guardrails.py` | **Not run** (unsafe on live runtime) | New installations start overly permissive rather than least-privilege. | None | Introduce a conservative first-install profile while never silently overwriting existing user `config.json`. |
| `P0-02` | Policy evaluation & default-deny for unknown tools | `P0` | `PARTIAL` | Security policy engine, MCP server dispatch | Explicit per-tool `allow`/`ask`/`deny` overrides work, but unregistered tools inherit the fallback default policy instead of failing closed. | `tests/test_guardrails.py` | **Not run** (unsafe on live runtime) | Open `P0` gap: unknown tools are not strictly denied by default. | `P0-04` | Enforce explicit fail-closed (`deny`) evaluation for any tool outside the authoritative registry. |
| `P0-03` | `read_only` profile blocks all mutating tools (incl. unlisted/external) | `P0` | `PARTIAL` | Profile manager, Admin Dashboard policy controls | Built-in `read_only` profile uses deny-by-default semantics, but Dashboard policy preset behavior is inconsistent for tools outside the static catalog. | `tests/test_phase7.py` | **Not run** (unsafe on live runtime) | Open `P0` gap: read-only enforcement is not uniform across all entry points and external tools. | `P0-02`, `P0-04` | Align Dashboard read-only preset with profile manager deny-by-default allowlisting. |
| `P0-04` | Authoritative tool registry (built-in + external MCP) & Access Scope enforcement | `P0` | `PARTIAL` | Security catalog, Access Scope engine, External MCP bridge, Admin Dashboard | Static catalog covers 61 built-in tools; external MCP tools are not unified in the catalog and are not uniformly constrained by local Access Scope rules. | `tests/test_phase6a.py`, `tests/test_phase6b.py` | **Not run** (unsafe on live runtime) | Open `P0` gap: external MCP tools lack unified policy/Access Scope governance. | None | Unify built-in and external MCP tool classification and enforce Access Scope across all tools. |
| `P0-05` | Protected application config & secret files from ordinary file tools | `P0` | `PARTIAL` | Path security engine, platform denylist defaults, MCP filesystem tools, productivity tools | Core token files are hard-protected, but application configuration, automation, and environment secret files lack complete protection across direct, indirect, and directory-level file operations. | `tests/test_guardrails.py` | **Not run** (unsafe on live runtime) | Open `P0` gap: sensitive application configuration files require strict protection from ordinary filesystem tools. | None | Separate canonical application-config location protection from global secret-name protection and harden directory-level file operations. |
| `P0-06` | Approval workflow for mutating & destructive tools | `P0` | `PARTIAL` | Approval queue, MCP server dispatch, profile manager | Cross-process approval queue (`approvals/pending.json` + SSE + timeout expiry) is implemented, but disabled by default and only covers a small subset of tools in the balanced profile. | `tests/test_guardrails.py` | **Not run** (unsafe on live runtime) | High-impact shell and file operations run without approval on default setups. | `P0-01` | Enable destructive-operation approval rules in the conservative first-install profile. |
| `P0-07` | Config migration path & backward compatibility | `P1` | `PARTIAL` | Configuration loader | Supports schema version field, non-destructive default merging, and preserving existing `config.json` on startup. | None | **No test** | No versioned migration report or explicit consent workflow when tightening security defaults. | `P0-01` | Add a non-destructive migration planner emitting a clear report before profile upgrades. |
| `P0-08` | Scheduled tasks obey MCP policy pipeline | `P0` | `MISSING` | Watchdog scheduler, Admin Dashboard task endpoints, background job manager | Local scheduled tasks execute via a separate path without full runtime policy, Access Scope, approval, audit-log, and output-sanitization checks (`INC-006`). | `tests/test_phase3.py` (CRUD only) | **Not run** (unsafe on live runtime) | Open `P0` gap: scheduled task execution operates outside standard MCP guardrails. | `P0-05`, `P2-01` | Route scheduled tasks through the shared Process Supervisor with full policy and redaction enforcement. |

---

### Phase 1 — Tailscale Port Isolation

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P1-01` | Explicit tunnel config (`https_port` in `{443, 8443, 10000}`, `force_overwrite: false`) | `P0` | `MISSING` | Configuration loader & example config, Admin Dashboard | Tunnel settings currently expose only mode, target port, and exposure mode; `https_port` and `force_overwrite` do not exist. | None | **No test** | Cannot isolate Gemini PC Agent from port `443` services (`INC-001`). | Phase 0 | Add validated `tunnel.https_port` & `tunnel.force_overwrite=False` with restart-required detection. |
| `P1-02` | Explicit `--https=<port> 127.0.0.1:<target>` spawning & safe teardown | `P0` | `PARTIAL` | Watchdog tunnel manager, Windows/Linux startup & shutdown scripts | Avoids `tailscale serve/funnel reset`, but omits explicit HTTPS port flags when spawning and tears down port `443` without verifying ownership. | None | **No test** | Open `P0` (`INC-001`): risk of overwriting or stopping unrelated services on port `443`. | `P1-01`, `P1-04` | Use explicit `--https=<port> 127.0.0.1:<target>` and restrict teardown strictly to verified agent-owned mappings. |
| `P1-03` | Accurate Tailscale tunnel configuration verification | `P0` | `PARTIAL` | Watchdog tunnel manager | Checks Tailscale JSON status for any active web handler rather than validating exact HTTPS port, backend target, exposure mode, and Funnel permission. | None | **No test** | False-positive health/configuration checks when another service uses Tailscale Serve/Funnel. | `P1-01` | Build a fixture-tested Tailscale JSON status parser verifying port, backend, mode, and ownership. |
| `P1-04` | Pre-flight Tailscale conflict detection & ownership verification | `P0` | `MISSING` | Watchdog, Windows/Linux startup scripts | No pre-flight conflict inspection exists before applying Tailscale mappings. | None | **No test** | Unrelated Tailscale mappings can be silently replaced during startup or restart. | `P1-01`, `P1-03` | Add shared read-only pre-flight conflict detection before any Serve/Funnel change. |
| `P1-05` | Dashboard Settings integration (port selector, conflicts, backend mapping, `force_overwrite` confirm) | `P1` | `MISSING` | Admin Dashboard backend & frontend Settings UI | Settings UI exposes only tunnel mode, target port, and public/private exposure. | None | **No test** | Administrators cannot inspect Tailscale port conflicts or select alternate HTTPS ports from the UI. | `P1-01`, `P1-04` | Add read-only Tailscale status endpoint and Settings UI with explicit overwrite confirmation. |
| `P1-06` | Accurate `public-url.txt` generation for ports `443`, `8443`, `10000` | `P1` | `PARTIAL` | Windows/Linux startup scripts, Admin Dashboard | Windows script selects the first mapping indiscriminately; Linux script derives URL from DNS name alone and omits non-443 ports. | None | **No test** | Generates inaccurate MCP URLs on alternate ports or multi-service hosts. | `P1-01`, `P1-03` | Generate `public-url.txt` strictly from the verified Gemini PC Agent mapping. |

---

### Phase 2 — Process Supervisor & Non-Blocking Execution

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P2-01` | Single shared Process Supervisor (`run_command`, `start_job`, scheduled tasks, templates/rerun) | `P0` | `MISSING` | MCP server, background job manager, Watchdog scheduler, Admin Dashboard | Three separate process-spawning paths exist with inconsistent timeout, logging, cancellation, and policy behaviors. | `tests/test_phase3.py` (basic `start_job`) | **Not run** (unsafe on live runtime) | Inconsistent lifecycle behavior and unguarded scheduler execution. | Phase 0 | Introduce a unified `process_supervisor.py` shared by all command execution paths. |
| `P2-02` | Async subprocess (`asyncio.create_subprocess_exec`) & OS process-tree management | `P0` | `PARTIAL` | MCP server, background job manager, OS process helpers | Uses synchronous subprocess calls; lacks Windows Job Objects (`KILL_ON_JOB_CLOSE`) and Linux `SIGTERM` → `SIGKILL` escalation; synchronous timeout may leave grandchild processes running. | `tests/test_platform_os.py` (kwargs check only) | Unit check in CI; **no tree-kill / hang test** | Open `P0` (`INC-002`): hanging child trees (e.g., `sftp`) can stall pipes or survive cancellation. | `P2-01` | Adopt async subprocesses + Windows Job Objects (fallback tree-kill) + Linux process-group escalation. |
| `P2-03` | Output pipe deadlock prevention & bounded memory | `P0` | `PARTIAL` | MCP server, background job manager | Background jobs stream to per-job log files but lack file size caps/retention and read full logs when tailing; synchronous commands buffer output in RAM. | None | **No test** | Potential pipe deadlocks or excessive memory growth on verbose/hanging commands. | `P2-01`, `P2-02` | Drain streams asynchronously to bounded log files with seek-based tailing and guaranteed handle cleanup. |
| `P2-04` | Gemini Web soft response timeout (`server.sync_command_soft_timeout`, ~12s) | `P0` | `MISSING` | Configuration loader, MCP server command runner | No soft timeout exists; synchronous commands block for up to minutes without handing off a `job_id`. | None | **No test** | Open `P0` (`INC-003`): commands exceeding ~20s fail with Gemini Web request timeouts. | `P2-01`, `P2-02` | Wait up to `sync_command_soft_timeout` (12s) and return `job_id` + partial output if still running. |
| `P2-05` | Standardized job lifecycle, concurrency cap, hard timeout, persistence & orphan cleanup | `P1` | `PARTIAL` | Background job manager | Persists recent jobs in `logs/jobs.json`, but lacks the 6 standardized states (`queued`/`running`/`succeeded`/`failed`/`timed_out`/`cancelled`), hard timeouts, concurrency limits, and restart orphan reconciliation. | `tests/test_phase3.py` | **Not run** (unsafe on live runtime) | Stale `"running"` records remain after restarts; runaway jobs never time out. | `P2-01`, `P2-02` | Implement full 6-state lifecycle, hard timeouts, concurrency caps, and startup PID reconciliation. |
| `P2-06` | Scheduled task integration into Process Supervisor | `P0` | `MISSING` | Watchdog scheduler | Scheduled tasks run in isolated daemon threads outside the job manager and security pipeline. | None | **No test** | Open `P0` (`INC-006`): unmonitored, unguarded task execution. | `P0-08`, `P2-01` | Route scheduled task execution through Process Supervisor with full security checks. |

---

### Phase 3 — Gemini Web File-Writing Compatibility

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P3-01` | Gateway false-positive URL filtering investigation (`INC-004`) | `P1` | `MISSING` | MCP filesystem tools, productivity tools | No URL compatibility diagnostics or fixture tests exist in the repository. | None | **No test** | Local/private URLs in file write arguments risk upstream Gemini Web rejection (`INC-004`). | Phase 0 | Document gateway behavior with harmless fixtures and pair with local template substitution. |
| `P3-02` | Allowlisted local template substitution (`{{GPA_LOCAL_AGENT_URL}}` / `write_template_file`) without Base64 bypass | `P1` | `MISSING` | MCP filesystem tools, configuration loader | No file-writing placeholder engine exists (existing template parsing applies only to Dashboard shell command templates). | None | **No test** | No transparent, safe local URL substitution mechanism for Gemini Web file writes. | `P0-05`, `P3-03` | Add dedicated `write_template_file` tool with strict non-secret allowlist, unknown-placeholder rejection, and full security checks. |
| `P3-03` | File operation correctness (atomic write, UTF-8/CRLF, Undo, audit, secret redaction, size limits) | `P1` | `PARTIAL` | MCP filesystem tools, productivity tools, Obsidian tools | Memory and Obsidian writes use atomic temp + `os.replace` + Undo + audit log; general `write_file` and `edit_file` still write non-atomically and lack file-size caps. | `tests/test_phase8_context.py` (`memory_*` only); `test_phase3.py`, `test_phase4.py`, `test_tools.py` | `test_phase8_context.py`: **77/77 PASS**; other 3 suites **not run** | Partial-write corruption risk on `write_file`/`edit_file`; missing isolated file-correctness tests. | `P0-05` | Standardize atomic writes and size limits across all file mutation tools and add isolated tests. |
| `P3-04` | End-to-end path security (symlink, traversal, location vs filename protection) | `P0` | `PARTIAL` | Path security engine, Obsidian tools, MCP filesystem tools | Obsidian tools enforce strict vault confinement; core path security resolves symlinks but requires stronger configuration-file and parent-directory containment protection (`P0-05`). | `tests/test_guardrails.py`, `tests/test_phase7.py` | **Not run** (unsafe on live runtime) | Open `P0` gap in configuration-file and directory-level path protection. | `P0-05` | Implement canonical location protection and bidirectional containment validation for destructive directory operations. |

---

### Phase 4 — Linux Parity & Multi-Node Support

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P4-01` | Dynamic node identity (`server.name`) | `P1` | `MISSING` | MCP server, Admin Dashboard, configuration loader | Service identity is hardcoded as `"WindowsPCAgent"` / `"WindowsPCAgentAdmin"` across all operating systems. | None | **No test** | Misleading node names on Linux and multi-node deployments (`INC-005`). | Phase 0 | Add configurable `server.name` with platform-aware defaults (`WindowsPCAgent` / `LinuxPCAgent`). |
| `P4-02` | Central platform capability registry & dynamic `list_tools()` filtering | `P1` | `PARTIAL` | OS abstraction layer, Context tools, MCP server, UIA tools | Display environment detection and text hints in `agent_bootstrap` exist, but dynamic tool discovery still advertises Windows-only UIA tools on Linux and GUI tools on headless hosts. | `tests/test_platform_os.py` (display detection only) | Unit check in CI; **no tool-filtering test** | Advertises tools that cannot execute on the active platform (`INC-005`). | `P0-04` | Build a central capability registry and enforce it identically in `list_tools()` and `call_tool()`. |
| `P4-03` | Native Linux autostart installer (`install-autostart.sh` & `systemd --user`) | `P1` | `PARTIAL` | OS abstraction layer, Windows autostart script | Python helper generates a user-systemd unit (and XDG fallback), but lacks a standalone `install-autostart.sh` CLI script, stops the active service when disabling autostart, launches watchdog without refreshing startup runtime metadata, and lacks quoted paths / validated unit ordering. | `tests/test_platform_os.py` (read-only status structure) | Read-only unit check in CI; **no systemd unit test** | Disabling autostart on Linux can drop active sessions; rebooting may use stale startup metadata (`INC-005`). | Phase 1 | Add `install-autostart.sh`, decouple autostart disable from live service stop, quote unit paths, ensure fresh config/token loading on boot, keep `enable-linger` opt-in. |
| `P4-04` | Dashboard autostart parity & accurate platform UI labels | `P2` | `PARTIAL` | Admin Dashboard backend & frontend | Backend autostart endpoints are cross-platform, but frontend copy hardcodes Windows-specific labels (autostart toast, drive labels, shell placeholders, static tool count). | `tests/test_phase6a.py` (Windows-only) | **Not run** (unsafe on live runtime) | Inaccurate Windows-centric UI text when managing Linux nodes (`INC-005`). | `P4-02`, `P4-03` | Expose OS and autostart backend metadata via `/api/status` and render OS-aware labels in UI. |
| `P4-05` | Multi-node clarity (identity, platform, capabilities, version, health, active jobs) | `P2` | `MISSING` | Admin Dashboard status API & UI, MCP `/health` | Health and status endpoints do not expose unified node identity, platform capability summary, or active job counts. | None | **No test** | Difficult to distinguish multiple Windows/Linux nodes across browser sessions. | `P4-01`, `P4-02`, `P2-05` | Add a structured `node` summary object to `/health`, `/api/status`, and the Dashboard header. |

---

### Phase 5 — Self-Diagnostic Mode (Doctor)

| Req ID | Category / Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P5-00` | CLI `--doctor` / `-Doctor` entry point & `PASS`/`WARN`/`FAIL` report | `P2` | `MISSING` | Windows/Linux startup & status scripts | No Doctor mode exists; only basic `-Status` / `--status` checks are available. | None | **No test** | No unified read-only diagnostic command for operators. | Phase 1–4 | Add read-only `doctor.py` wired to `start.ps1 -Doctor` and `start.sh --doctor`. |
| `P5-01` | System diagnostics (OS, Python, `.venv`, deps, `VERSION`) | `P2` | `PARTIAL` | Startup scripts, setup scripts, config version helper | `.venv` and `mcp 1.x` checks run only during start/setup flows, not as a read-only diagnostic report. | None | **No test** | Cannot audit environment/dependency health without starting or restarting services. | `P5-00` | Expose read-only system and dependency checks inside `doctor.py`. |
| `P5-02` | Process diagnostics (MCP, Admin, Watchdog, Supervisor, active jobs) | `P2` | `PARTIAL` | Startup status checks, Admin status API, job manager | Reports watchdog heartbeat age and PIDs, but omits Process Supervisor status and active/orphan job counts. | None | **No test** | Stalled or orphaned jobs are not surfaced in CLI status. | Phase 2 | Integrate Process Supervisor active/orphan job reporting into `doctor.py`. |
| `P5-03` | Network diagnostics (ports `8767`/`8768`, backend health, Tailscale status, configured vs actual HTTPS port, conflicts) | `P2` | `PARTIAL` | Startup status checks, Watchdog | Probes `/health`, but does not inspect Tailscale Serve/Funnel mappings or detect port conflicts. | None | **No test** | Cannot proactively warn about `INC-001` Tailscale port conflicts. | Phase 1 | Reuse Phase 1 read-only Tailscale conflict parser in `doctor.py`. |
| `P5-04` | Security diagnostics (tokens, ACL/`0600`, config validity, active profile, approvals, protected paths) | `P2` | `MISSING` | Startup status checks, config validation | Basic status only checks MCP token file presence; lacks file permission, Admin token, schema, profile, approval, and protected-path checks. | None | **No test** | Weak permissions or permissive security settings remain invisible. | Phase 0 | Add strictly read-only security diagnostics (never printing secret values). |
| `P5-05` | GUI diagnostics (Windows session, Linux DISPLAY/Wayland, screenshot backend, clipboard) | `P2` | `MISSING` | OS abstraction layer, MCP server, Linux setup script | Detection helpers exist internally, but are not exposed as a non-intrusive read-only diagnostic check. | `tests/test_platform_os.py` | Unit display detection only | No safe read-only GUI readiness report. | Phase 4 (`P4-02`) | Expose capability registry status read-only without capturing screenshots or simulating input. |
| `P5-06` | Endpoint diagnostics (local MCP `/health`, Admin `/health`, tunnel connectivity, auth health) | `P2` | `PARTIAL` | Startup status scripts, MCP & Admin `/health` | Local health probes exist; Linux `--status` skips public tunnel checks, and neither OS validates read-only authentication health. | `tests/test_auth.py` (manual) | **Not run** | Token drift between disk and active server is not caught by status checks. | `P5-00` | Add public probe parity and read-only auth check (e.g., verify unauthenticated `/mcp` returns `401`). |

---

### Phase 6 — Automated Testing & Release

| Req ID | Requirement | Priority | Status | Primary Components | Implementation Summary | Related Tests | Test Verification Status | Gaps & Risks | Dependency | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| `P6-01` | Incident regression tests (`I1` Tailscale, `I2` Process, `I3` Security, `I4` Linux) | `P0` | `PARTIAL` | Test suites (`tests/`) | Isolated tests exist only for `platform_os` and Phase 8 context (`77/77 PASS`); dedicated regression suites for `I1`–`I4` do not yet exist. | 11 files (only 2 isolated) | Only `test_phase8_context.py` verified locally (`77/77 PASS`) | Open `P0` gate gap: no automated acceptance coverage for `INC-001`..`INC-007`. | Phase 0–4 | Build isolated acceptance suites alongside each phase. |
| `P6-02` | Test isolation & runtime safety | `P1` | `PARTIAL` | `tests/test_phase8_context.py` vs legacy suites | Phase 8 suite proves zero production runtime delta; 8 legacy suites mutate live server config, tokens/TOTP, startup entries, Undo stack, or desktop GUI. | All 11 test files | Audited statically (Section 4) | Running legacy suites against an active host can disrupt Gemini Web sessions or evict user Undo snapshots. | None | Refactor legacy suites to isolated default mode with explicit `--live-*` opt-in. |
| `P6-03` | GitHub Actions Windows/Linux CI matrix | `P1` | `PARTIAL` | `.github/workflows/ci.yml` | Runs `ubuntu-latest` + `windows-latest` matrix with `mcp 1.x` check, partial `py_compile`, `test_platform_os.py`, and Linux shell checks; omits `test_phase8_context.py`, several Python modules, `install.sh` syntax check, linting, and config schema validation. | `ci.yml` | Audited statically | Regressions outside `platform_os.py` are not caught by CI. | `P6-01`, `P6-02` | Expand `ci.yml` to run isolated `test_phase8_context.py`, full `py_compile`, `bash -n install.sh`, schema validation, and linting. |
| `P6-04` | Release workflow & gate procedure | `P1` | `PARTIAL` | `.github/workflows/release.yml`, `VERSION`, release docs | Automates uploading Windows/Linux installer assets on `v*` tags, but does not gate on CI pass, does not verify `VERSION == <tag>`, and lacks an `-rc` release candidate procedure. | None | Audited statically | Untested tags or version mismatches could publish broken assets. | `P6-03` | Enforce CI prerequisite and `VERSION` verification in `release.yml` and formalize RC promotion. |

---

## 2. Open Security Findings Summary (P0 / P1)

All items below remain **OPEN / UNFIXED** as of the **2026-12-04** static repository audit (not actively exploited; exact line-level references and internal call paths are maintained in private audit documentation):

1. **[P0 — `INC-007` / `P0-01`] Permissive First-Install Defaults (Configuration Defaults):** Fresh installations start without least-privilege restrictions or destructive-action approvals.
2. **[P0 — `INC-007` / `P0-02`] Unregistered Tool Fallback Policy (Security Policy Engine):** Unknown or unregistered tools do not fail closed (`deny`) when default policy is permissive.
3. **[P0 — `INC-007` / `P0-03`] Read-Only Preset Inconsistency (Admin Dashboard / Profile Manager):** Read-only enforcement is not uniformly deny-by-default across all administrative preset paths and external tools.
4. **[P0 — `INC-007` / `P0-04`] External MCP Access Scope Coverage (Access Scope Engine / External MCP Bridge):** External MCP tools are not governed by the same unified registry and local Access Scope rules as built-in tools.
5. **[P0 — `INC-007` / `P0-05`, `P3-04`] Sensitive Configuration & Path Protection Gaps (Path Security / Filesystem Tools):** Application configuration, automation, and environment secret files require stronger direct, indirect, and directory-level protection from ordinary filesystem tools.
6. **[P0 — `INC-006` / `P0-08`, `P2-06`] Unguarded Scheduled Task Execution (Watchdog Scheduler):** Local scheduled tasks execute outside the MCP policy, Access Scope, approval, audit-logging, and output-sanitization pipeline.
7. **[P1 — `P3-03`] File Mutation Atomicity & Redaction Consistency (Filesystem Tools):** General file write/edit operations still write non-atomically and lack unified file-size caps and output redaction coverage.

---

## 3. Cross-Platform Gap (Windows vs Linux — From Repository Source)

| Area | Windows (Repository Source) | Linux (Repository Source) | Affected Components |
|---|---|---|---|
| MCP & Admin identity | Windows service names | Same hardcoded Windows service names | MCP server, Admin Dashboard |
| Dynamic tool filtering | All 61 tools relevant | Still advertises Windows-only UIA tools and headless-incompatible GUI tools | MCP server, UIA tools |
| Autostart CLI script | Dedicated PowerShell autostart & shortcut scripts | No standalone `install-autostart.sh` CLI script | Installer scripts, OS abstraction layer |
| Autostart disable side effect | Removes startup entry only (keeps active service running) | Disabling autostart also stops the running user service | OS abstraction layer |
| Autostart boot path | Starts via `start.ps1` (refreshes startup metadata & preflight checks) | User-systemd unit launches Watchdog directly without refreshing startup metadata or quoting paths | OS abstraction layer, startup scripts |
| Startup/stop Tailscale teardown | Stop flow tears down port `443` without ownership check | Both start and stop flows tear down port `443` without ownership check | Windows/Linux startup scripts |
| Public URL & status parity | Probes public health; reads Tailscale JSON mapping | `--status` skips public health probe; `public-url.txt` omits non-443 ports | Windows/Linux startup scripts |
| Process termination | Process-tree kill without Windows Job Objects | Single-signal process-group kill without graceful escalation | OS process helpers |
| Dashboard UI strings | Matches Windows conventions | Hardcodes Windows-specific labels (autostart toast, drive prefix, shell placeholder, static tool count) | Dashboard frontend |
| Default install directory | User profile `Gemini-PC-Agent` | User home `gemini-pc-agent` | Windows/Linux 1-line installers |
| Security docs | Documents Windows ACLs & stop command | Missing Linux `chmod 600` and `./start.sh --stop` guidance | `SECURITY.md` |

---

## 4. Test Safety Inventory (All 11 Files in `tests/`)

> **Developer Safety Warning:** Do **not** run the 8 unsafe suites against a live host running an active Gemini Web session. Doing so can mutate `config.json`, alter Access Scope, clear TOTP settings, evict user Undo snapshots, or interfere with active desktop windows.

| File | Coverage | Endpoints Used | Files / Config Modified | Processes / Services Touched | Undo & Audit Log | Isolated? | Safe on Active Runtime? | Verification Status (2026-12-04) |
|---|---|---|---|---|---|---|---|---|
| `tests/test_platform_os.py` | Unit tests for `platform_os.py` (OS, display, `echo`, perms, system metrics, PIDs, windows, autostart RO, denylist) | None (in-process) | 1 temporary file (removed in `finally`) | Short `echo` subprocess | No | **Yes** | **SAFE** | Runs in CI (not re-run locally in Batch 1–3) |
| `tests/test_phase8_context.py` *(default mode)* | Unit + isolated `PolicyFastMCP` integration for `context_tools.py`, edge cases W1–W6, atomic restore, secret redaction | None in default mode *(opt-in `--live-readonly` / `--live-mutate`)* | `tempfile.TemporaryDirectory()` only | None in default mode | Redirected to temp dir (`W5d`–`W5e` verified 0 prod delta) | **Yes (default)** | **SAFE (default)** | **VERIFIED: 77/77 PASS (`FAILS=0`)** |
| `tests/test_auth.py` | 5 token auth checks (none, wrong, path, query, header) | Live MCP (`BASE/mcp`) | None | Live MCP server (`list_tools`) | No Undo; consumes live in-memory rate-limit quota | **No** | **Relatively safe (read-only)**, but not isolated and consumes live server rate limiter | Not run in Batch 1–3 |
| `tests/test_tools.py` | 20-tool smoke test | Live MCP (`127.0.0.1:8767`) | Temp log files, `shots/*.png`, clipboard | **Launches `notepad.exe` (never closed)**, moves mouse, presses `F5` | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |
| `tests/test_guardrails.py` | F-201..F-209 security guardrails | Live MCP (`8767`) + Admin (`8768`) | Live `config.json`, TOTP config, `approvals/pending.json`, test file | Live MCP & Admin servers | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |
| `tests/test_phase3.py` | F-301..F-310 productivity features | Live MCP (`8767`) + Admin (`8768`) | Live `memory.md` (non-atomic restore), `prompts.json`, `tasks.json`, `logs/jobs.json`, clipboard, export file | Live MCP & Admin servers, spawns job | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |
| `tests/test_phase4.py` | F-401..F-410 smart agent features | Live MCP (`8767`) + Admin (`8768`) | `shots/*.jpg`, test file, `templates.json`, `logs/jobs.json` | Live MCP & Admin servers, OS `prevent_sleep`, spawns job | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |
| `tests/test_phase5.py` | F-501/503/507 browser, git, resources/prompts | Live MCP (`8767`) + Admin `/` | `shots/*.png` | Launches Playwright Chrome/Chromium inside live MCP server | `actions.log` | **No** | **UNSAFE (not isolated)** | Not run |
| `tests/test_phase6a.py` | F-601 Autostart & F-602 Access Scope | Live MCP (`8767`) + Admin (`8768`) | Windows Startup shortcut, live `config.json` (`access_scope`), test file | Live MCP & Admin servers (**can block active Gemini Web session**) | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |
| `tests/test_phase6b.py` | F-603 External MCP Hub | Live MCP (`8767`) + Admin (`8768`) | Live `mcp_servers.json` (**unlinked if empty**), dummy MCP script | Spawns external stdio MCP subprocess from live servers | `actions.log` | **No** | **UNSAFE** | Not run |
| `tests/test_phase7.py` | Profiles, Agent Brain, Obsidian Vault | Live MCP (`8767`) + Admin (`8768`) | Live `config.json`, `AGENT_RULES.md` (non-atomic restore), test vault folder | Live MCP & Admin servers | **Yes** (`undo/` + `actions.log`) | **No** | **UNSAFE** | Not run |

---

## 5. CI & Release Workflow Gaps

- **`.github/workflows/ci.yml`:**
  - Python compilation step omits `agent_brain.py`, `profiles.py`, and most test files under `tests/`.
  - Does not execute `tests/test_phase8_context.py` despite its 100% isolated cross-platform default mode.
  - Linux script syntax check covers `setup.sh`, `start.sh`, and `new-token.sh`, but skips `install.sh`.
  - Lacks linting, `config.example.json` schema validation, and automated Windows/Linux installer smoke verification.
- **`.github/workflows/release.yml`:**
  - Triggered directly on `v*` tag push without requiring `ci.yml` success first.
  - Does not assert that `VERSION` matches the pushed tag.
  - No built-in release candidate (`-rc`) promotion or P0 gate enforcement.

---

## 6. Audit Limitations & Follow-Up Documentation Sync

1. **Static Audit Scope:** Except for `tests/test_phase8_context.py` (`77/77 PASS` isolated), all Phase 0–6 findings are derived from static source inspection on `2026-12-04`.
2. **Blocked Live Diagnostics (`NO MCP RESTART`):** Live Tailscale CLI mutations, live hanging-SFTP profiling (`INC-002`), live Dashboard restart reproduction (`INC-008`), and execution of the 8 mutating legacy test suites were intentionally skipped.
3. **Linux Deployment Not Inspected Live:** `<linux-deploy-dir>` (remains at `v1.4.0`) was not modified or tested during this audit.
4. **Separate Documentation Sync Recommended (Not Modified in This Task):**
   - `docs/ROADMAP.md` stops at an earlier milestone (`v1.0.0`, 54+ tools) and lists already-shipped features as future ideas.
   - `README.md` contains restart-recovery wording (`stateless_http`) that conflicts with the open `INC-008` investigation and lists legacy mutating test commands without live-runtime safety warnings.
   - `SECURITY.md` focuses on Windows guidance and should be expanded with Linux permission/shutdown guidance once Phase 0 and Phase 4 progress.

# Changelog — Gemini PC Agent

## [Unreleased]

## [1.9.0] — 2026-12-27

### Windows UI Automation Pre-Limit Filtering (`#19`, PR `#22`, `2026-12-27`)
- `tools/uia.py`, `tests/test_uia.py`, `.github/workflows/security-gate.yml` (via PR `#22` by `@sep-zxy`): filtered Windows UI Automation controls by `name_filter` and `control_type` via `pos.filter_subprocess_env()` (`GEMINI_UIA_NAME`, `GEMINI_UIA_TYPE`) ahead of `$c.BoundingRectangle` and the result cap so matching controls past node 200 are discovered without leaking parent secrets, sanitized filter inputs via `_clean_filter()`, rejected empty cleaned click names before running PowerShell, and added standalone `unittest` regression suite `tests/test_uia.py` wired into CI.

### Windows ACL Parity & Linux KDE Wayland `spectacle` Screenshot Backend (`2026-12-26`)
- `platform_os.py`, `security.py`, `watchdog.py`, `start.ps1`, `new-token.ps1`: hardened Windows owner-only ACL enforcement (`USERDOMAIN\USERNAME` with fallback to `USERNAME`, error-guarded `icacls`), cleared stale explicit ACEs before applying rules in `new-token.ps1`, applied `restrict_file_permissions()` inside `security._write_json_atomic(..., mode=0o600)` and `watchdog._atomic_write_text(..., mode=0o600)` on Windows, and added `Restrict-SensitiveFileAcl` in `start.ps1` for `logs/runtime.json` and `public-url.txt`.
- `doctor.py`: expanded `_default_perm_checker()` Windows broad-principal checks to flag `NT AUTHORITY\Authenticated Users` / `Authenticated Users` and expanded `_check_security()` to audit `oauth-password.txt`, `oauth_store.json`, `mcp_servers.json`, `public-url.txt`, `logs/runtime.json`, and `logs/task-integrity.key` when present.
- `platform_os.py`, `capabilities.py`: added `"desktop"` (`XDG_CURRENT_DESKTOP`) to `detect_display_env()`, added Linux KDE Plasma Wayland `spectacle` screenshot support (`-b -n -f -o` in a private temp directory, preferring `spectacle` on KDE Wayland and falling back `grim` -> `spectacle` on other Wayland compositors), and updated `detect_platform_capabilities()` accordingly.
- `tests/test_doctor.py`, `tests/test_platform_os.py`, `tests/test_linux_parity.py`: added isolated regression tests covering Windows ACL fallback/broad-ACE/expanded-file checks, atomic writer ACL hooks, `start.ps1` ACL wiring, and KDE/non-KDE Wayland `spectacle` selection and fallback.

### Reliability, Windows PowerShell & DX Fixes (`#17`, `#18`, `#20`, `#21`, `2026-12-26`)
- `server.py`, `tools/window_ext.py`, `config.py`, `config.example.json`: offloaded synchronous tool callables off the asyncio event loop inside `PolicyFastMCP.add_tool()` (preserving original `fn_metadata`/`inputSchema`), converted `wait_for_window` and `sleep_seconds` to `async def` with `asyncio.sleep()` and `12s`/`10s` per-call caps, and lowered default `server.sync_command_soft_timeout` from `12` to `8` seconds (`#21`).
- `platform_os.py`, `watchdog.py`, `admin.py`, `doctor.py`, `start.sh`: added `is_loopback_url()` / `urlopen_loopback_safe()` using a proxy-free opener strictly for loopback URLs (and raised `watchdog.http_health_alive()` default timeout from `3s` to `5s`) so local proxy software never triggers spurious watchdog restarts (`#21`).
- `start.ps1`, `start.sh`: restricted `cloudflared` tunnel teardown/cleanup strictly to `cloudflare` mode (`-IncludeTunnel:($Mode -eq "cloudflare")` on Windows and `MODE == "cloudflare"` on Linux) so `-Mode none` never kills a shared named-tunnel service (`#17`).
- `platform_os.py`, `process_supervisor.py`, `tools/context_tools.py`, `.gitignore`: added `needs_powershell_script_file()` and `prepare_windows_powershell_script()` (UTF-8 BOM temp `.ps1` executed via `-File`, cleaned up across all `_ManagedJob` exit paths rather than before background completion), defaulted `PYTHONIOENCODING=utf-8` on supervisor jobs, and updated Windows runtime notes (`#18`).
- `agent_brain.py`, `server.py`, `security.py`, `config.py`: fixed the `pc://memory/notes` truncation URI typo to `pc://memory`, softened base GUI instructions so `AGENT_RULES.md` overrides cleanly, returned `[Image, TextContent]` metadata from `take_screenshot`, truncated oversized audit details via `sanitize_log_detail()` (`MAX_AUDIT_DETAIL_CHARS=600`), added structured `run_command` telemetry (`status`, `exit_code`, `duration_ms`, `job_id`), and added opt-in `security.log_read_only_tools` (default `false`) (`#20`).
- `tests/test_issue_batch_fixes.py`, `tests/test_process_supervisor.py`, `.github/workflows/security-gate.yml`: added standalone isolated regression suite covering `#17`, `#18`, `#20`, and `#21`, updated soft-timeout default assertion to `8`, and wired the new suite into CI.

### Tailscale Funnel Diagnostics & Teardown Idempotency (`2026-12-22`)
- `tailscale_manager.py`: made `safe_teardown_tunnel()` treat `serve --https=<port> off` returning `"handler does not exist"` after a successful `funnel --https=<port> off` as idempotent success (Tailscale `1.106+`).
- `doctor.py`: added `_resolve_public_ipv4s()` (`dig @1.1.1.1`) and `_probe_https_ip()` (TLS + SNI per resolved IPv4) to report `public_funnel_ips` warnings when a subset of public Tailscale Funnel ingress IPs fail even though local MagicDNS returns `200 OK`.

### Linux `systemd` Lifecycle Control, Watchdog Lock & `Restart MCP` UI (`2026-12-22`)
- `platform_os.py`, `admin.py`, `start.sh`: prevented Dashboard full restarts on Linux `systemd --user` hosts from terminating their own `start.sh` helper inside `KillMode=control-group`. Added `LINUX_SYSTEMD_SERVICE`, `_linux_systemd_env()` (`XDG_RUNTIME_DIR`/`DBUS_SESSION_BUS_ADDRESS` fallbacks), `linux_systemd_service_info()`, `should_use_systemd_user_control()`, and `run_linux_systemd_control()` (`systemctl --user --no-block`), returned `503 systemd_bus_unavailable` when inside the unit cgroup without a reachable user bus, and updated `start.sh` to stop/reuse `gemini-pc-agent.service` when no CLI overrides are supplied.
- `watchdog.py`, `tests/_isolated_harness.py`: added cross-platform non-blocking single-instance OS file lock (`logs/watchdog.lock` via `fcntl.flock` on POSIX / `msvcrt.locking` on Windows; exits `0` cleanly when another watchdog holds the lock) and bounded exponential rapid-crash backoff (`compute_crash_backoff()`, capped at `30s`) to eliminate dual-watchdog `Errno 98` crash loops.
- `web/index.html`, `web/i18n.js`, `web/app.js`, `tests/test_restart_resilience.py`: added a dedicated **Restart MCP** (`data-ctrl="restart_mcp"`) button across all 5 locales, handled non-OK and connection-drop responses cleanly in `runControl()`, and added isolated tests `R7`–`R9` covering lock contention, crash backoff, systemd routing, and UI wiring.

### External MCP Hardening (`2026-12-22`)
- `tool_registry.py`, `tools/mcp_bridge.py`: reconciled external MCP tools on re-discovery (pruning removed tools), preserved `annotations.readOnlyHint` strictly as informational metadata (`read_only_hint`) while keeping `risk_tier=RiskTier.MUTATING` and `mutates_state=True`, and fixed `set_external_server_enabled()` overwriting `read_only_hint`. Fixed `call_external_tool()` defaulting missing `enabled` to `True` instead of `False`, reconciled stale disabled servers inside `list_external_tools()`, and added `invalidate_cache()` plus `shutdown_bridge()` cleanup for in-flight bridge tasks and registry state.
- `tools/mcp_bridge.py`, `admin.py`: saved `mcp_servers.json` atomically with POSIX `0600` mode, redacted `headers`/`env` secrets in `GET/POST /api/mcp-servers` and toggle responses (preserving stored secrets via `merge_redacted_secrets()` when `[REDACTED]` is submitted), rejected shell interpreters and CR/LF/NUL control chars for `stdio` servers, and added SSRF/cloud-metadata URL & DNS validation (`validate_remote_url()`, allowing loopback by default and non-loopback RFC1918 only with `allow_private_network=True`). Unregistered external tools and invalidated cache on server disable/delete.
- `security.py`, `server.py`: enforced fail-closed `ScopeKind.EXTERNAL` access-scope rules in `check_access_scope()` (blocking external command/execution tools in `project`/`app`/`combined` modes and confining path-like arguments to `allowed_projects`), enforced `check_external_tool_arguments()` even in `full` scope (blocking `HARD_PROTECTED_FILENAMES`, `.git`, and path denylist), denied disabled external servers in `effective_policy()` even with stale `allow` overrides, and wired `shutdown_bridge()` into `server.build_app()` lifespan cleanup.
- `admin.py`, `web/index.html`, `web/app.js`: exposed enabled external tools in `GET /api/tools` (`source="external_mcp"`, `read_only_hint`) without altering built-in tool counts (`62` Windows / `60` Linux), enabled per-tool overrides for registered external tools in `PUT /api/tools/policy`, added `all_deny` preset with `scope="external"` writing explicit `"deny"` overrides (and preserved explicit external `deny` overrides across other presets), and added **Deny All External** plus `External` / `RO hint` Dashboard badges.
- `tests/test_external_mcp_hardening.py`, `.github/workflows/security-gate.yml`: added isolated regression suite covering `mcp_servers.json` `0600`, secret redaction/merge, stdio shell rejection, SSRF/metadata/DNS blocking, registry pruning, disabled-server deny, fail-closed command/path confinement, policy presets, and lifespan shutdown cleanup; wired into CI (`PASS=30 FAIL=0 SKIP=1`, `ZERO_PROD_DELTA=PASS`).

### Security Hardening: Runtime Token Removal, Path Containment & Atomic Permissions (`2026-12-22`)
- `security.py`, `watchdog.py`, `start.sh`, `start.ps1`: stopped storing the plaintext MCP bearer token in `logs/runtime.json` and eliminated Linux `argv` token exposure (`sys.argv[6]` in `start.sh`). Added `watchdog.load_mcp_token()` to read `secret-token.txt` directly in memory (respecting `auth.enabled`), added optional `mode: int | None = None` support to `security._write_json_atomic()` (atomic POSIX `os.open(..., mode)` + `os.chmod` before `os.replace`), and enforced `0600` permissions when writing `logs/runtime.json` in `watchdog.sync_runtime_from_config()` and `start.sh` (with exception-safe `.tmp` cleanup).
- `config.py`, `watchdog.py`, `admin.py`, `tests/test_linux_parity.py`: added `_validate_token_filename()` and `resolve_safe_token_path()` so `auth.token_file` and `admin.token_file` must be plain filenames strictly contained inside the project root (rejecting `/`, `\`, `..`, absolute paths, Windows ADS `:`, and symlinks escaping the root).
- `start.sh`, `watchdog.py`, `tests/test_tailscale_isolation.py`: enforced `0600` POSIX permissions when writing `public-url.txt` (via `umask 077` + `chmod 600` in `start.sh` and atomic `_atomic_write_text(..., mode=0o600)` in `watchdog.sync_cloudflare_public_url()`), and refreshed `load_mcp_token()` before every `spawn_server()` restart in `watchdog.main()` so rotated tokens take effect automatically on server restarts.

### Test Isolation & Dev Dependency Alignment (`2026-12-22`)
- `tests/_isolated_harness.py`, `tests/test_linux_parity.py`, `tests/test_tailscale_isolation.py`, `tests/test_symlink_junction_containment.py`: isolated `watchdog.LOG_FILE`, `watchdog.HEARTBEAT`, `watchdog.STATE`, and `security.ACTION_LOG` to temporary test directories so test runs produce zero delta on production `logs/watchdog.log`, `logs/actions.log`, and `logs/runtime.json`; added `logs/watchdog.log` to `_PROD_TRACKED_FILES` and added regression checks for non-secret `0600` `runtime.json` and `load_mcp_token()`.
- `requirements-dev.txt`, `.github/workflows/security-gate.yml`: pinned test-only dependencies (`pytest==9.2.0`, `websockets==17.4`) in `requirements-dev.txt` and wired the CI security-gate workflow to install from it while keeping runtime `requirements.txt` lean.
- `docs/CURRENT-STATE.md`, `docs/NEXT-ACTIONS.md`: synchronized Linux production workspace paths (`~/src/gemini-pc-agent`, archive at `~/Project-Program/Gemini-PC-Agent-Archive`), `v1.8.2` release status, and post-`v1.8.2` verification evidence.

## [1.8.2] — 2026-12-21

### Linux `systemd` Autostart & Watchdog PID Ownership
- `platform_os.py`, `tests/test_linux_parity.py`: split `_systemd_path()` (unquoted literal path with CR/LF stripped and `%` → `%%`) from `_systemd_quote()` (quoted `ExecStart*` args with CR/LF stripped and `\`, `"`, `%` escaped) so `WorkingDirectory=` loads cleanly in `systemd --user` (fixing `WorkingDirectory= path is not absolute`). Verified empirically with `systemd-analyze --user verify` and live `systemctl --user start` across spaces, `%`, `\`, and `"`.
- `tests/test_linux_parity.py`: made `systemd` `ExecStart` / `ExecStartPre` path assertions OS-separator independent so Windows CI runners pass cleanly (`e6c9d3f`).
- `watchdog.py`, `doctor.py`, `tests/test_doctor.py`: added cross-platform `_atomic_write_json()` (`tempfile.mkstemp` + `os.replace`) for `state.json` and `heartbeat.json`, recorded `watchdog_pid=os.getpid()` directly from `watchdog.py` startup and heartbeats (independent of `start.sh` / `start.ps1`), and preferred live `heartbeat.json` `watchdog_pid` in `doctor.py` over stale `state.json` (`D11` regression checks added).

## [1.8.1] — 2026-12-21

### Config Integrity, OAuth HEAD Probe & Firefox Troubleshooting (`#13`)
- `admin.py`, `web/app.js`, `tests/test_tailscale_isolation.py`: fixed a critical partial `PUT /api/config` data-loss bug where saving `{ security: { default_policy: ... } }` overwrote omitted settings (including `tunnel.expose`, `auth.public_base_url`, `security.active_profile`, `security.access_scope`, and `security.tool_policy`) with `DEFAULT_CONFIG` and synced watchdog back to private mode. Added `_merge_config_patch()` (replacing map keys `tool_policy` / `template_placeholders` wholesale when explicitly supplied while preserving omitted fields). Fixed `syncToolsDefaultPolicy()` reading `data.config` instead of top-level `GET /api/config` response (which wiped `state.config` and reverted the dropdown to `deny`).
- `oauth_server.py`, `tests/test_oauth21.py`: handled unauthenticated `HEAD /mcp` probes with a narrow empty `200 OK` response (`Allow: POST, HEAD`, `Cache-Control: no-store`, RFC 9728 `WWW-Authenticate`) without entering MCP dispatch, while keeping `POST`/`GET`/`DELETE /mcp` strictly returning `401 Unauthorized`.
- `README.md`: added troubleshooting guidance for Firefox Enhanced Tracking Protection blocking cross-origin Gemini OAuth redirect chains.

### Windows Subprocess Decoding, ACL Diagnostics & Detached Startup (`#15`)
- `platform_os.py`, `doctor.py`, `tools/productivity.py`, `tailscale_manager.py`, `tests/test_platform_os.py`, `tests/test_doctor.py`: added `decode_process_bytes()` (`utf-8-sig` → `oem` → `mbcs` → `gbk` → `cp936` → `utf-8` replace) to prevent `UnicodeDecodeError` on non-UTF-8 Windows locales (`icacls`, `taskkill`, `powershell.exe`), made the Windows `decode_process_bytes()` test assertions cp1252-stdout and OEM-locale safe (`9fcd844`), and added explicit `encoding="utf-8", errors="replace"` in `tailscale_manager._run_cli()`.
- `doctor.py`, `tests/test_doctor.py`: returned `WARN` instead of `PASS` when `icacls` exits `0` with empty stdout/stderr.
- `start.ps1`: passed `Win32_ProcessStartup` with `ShowWindow = [uint16]0` in `Start-Detached` (with safe fallback) to suppress console window flashes when launching the watchdog.

### Windows Upgrade Nesting & CRLF Test Fix (`#14`, `#16`)
- `install.ps1`, `tests/test_compact_output.py`, `tests/test_installer_integrity.py` (via PR `#16` by `@kiqicc`): copied release entries directly into `$TargetDir` instead of nesting existing subdirectories (`web/web/`), wrote compact-output test fixtures as UTF-8 bytes to prevent CRLF failures on Windows, and added a Windows upgrade regression test (`v1.5.1` → `v1.5.2`).

## [1.8.0] — 2026-12-18

### Configurable Output Truncation & Compact Output Mode (`Batch B-006` / `REV-006`)
- `config.py`, `config.example.json`, `web/index.html`: added `server.compact_output` (`False` by default) and `server.compact_output_chars` (`8000` default, clamped `500`–`50000`) alongside validated hot-reload `server.max_output_chars` (`500`–`200000`), and moved output controls into a dedicated **Tool Output & Context Guard (`Hot-Reload`)** fieldset in Dashboard Settings (Issue `#2`, `REV-006`).
- `server.py`, `tests/test_compact_output.py`: implemented hot-reload `_effective_output_settings()`, `_compact_text()` (ANSI/CRLF/whitespace noise stripping), head+tail compact clipping, central `PolicyFastMCP.call_tool()` output shaping (`_shape_tool_result()` / `_shape_content_blocks()`) that enforces cumulative text budgets while preserving `ImageContent`, `pending_approval` dicts, and valid minified JSON for `agent_bootstrap`/`prompt_list`/`prompt_get`, plus `read_file` cache-key awareness (`18/18` checks passing).

### Shell Containment, Token Protection & Approval Locking (`Batch B-005b` / `REV-016`–`REV-017`)
- `security.py`, `SECURITY.md`, `tests/test_phase0_security.py`: hardened `_command_stays_in_projects()` with `_tokenize_shell_for_scope()` (splitting redirections/chains `<`, `>`, `>>`, `;`, `|`, `&`, `(`, `)`, `,` while blocking `//` POSIX root bypasses, `..`, `~`/`~user`, `%VAR%`, `$env:`, `$HOME`, UNC paths, and drive-relative `C:file` escapes), blocked references to `HARD_PROTECTED_FILENAMES` inside `check_command()`, and documented OS user-boundary semantics in `SECURITY.md` (Issue `#9` `H1`/`H2`, `REV-016`).
- `security.py`, `web/app.js`, `tests/test_phase0_security.py`: added `_approvals_cross_process_lock()` (`fcntl.flock` on POSIX / `msvcrt.locking` on Windows over dynamic `APPROVALS_FILE.with_suffix(".lock")`) for `list_approvals()`, `decide_approval()`, and `request_approval()`, preserved up to `8000` command chars (`2000` for other keys) with `args_truncated` persistence, surfaced truncation notices in `build_impact_preview()` and the Approvals UI (including expandable `Show full args`/`Collapse` toggle and `EXPIRED (RETRY REQUIRED)` guidance for `pending_ticket` rows) (Issue `#9` `M7`/`M1`, `REV-017`).

### Cloudflare Quick Tunnel & Security Quick Wins (`Batch B-005a` / `REV-011`–`REV-015`, `REV-018`)
- `watchdog.py`, `start.sh`, `start.ps1`, `oauth_server.py`, `admin.py`, `tests/test_tailscale_isolation.py`: invoked `cloudflared` with `--protocol http2` and `http://127.0.0.1:<port>`, cleared stale `tunnel.log`/`tunnel.err.log` before Quick Tunnel restarts, scoped Windows `cloudflared.exe` teardown, synced live `trycloudflare.com` URLs to `public-url.txt`/`logs/state.json` and OAuth metadata, and prevented stale `state.json` modes from overriding the active tunnel mode (Issue `#12`, `REV-011`).
- `tools/browser.py`, `config.py`, `tests/test_phase0_security.py`: blocked service workers (`service_workers="block"`) inside Playwright browser contexts and coerced invalid `tunnel.expose` values fail-closed to `"private"` (Issue `#9` `M5`/`M4`, `REV-012`).
- `security.py`, `server.py`: added `sanitize_log_detail()` to redact secrets and escape raw newlines before writing to `logs/actions.log` (Issue `#9` `M2`/Low, `REV-013`).
- `server.py`, `tests/test_oauth21.py`: trimmed local host/executable/node reconnaissance details from unauthenticated `/health` responses (Issue `#9` `M3`, `REV-014`).
- `oauth_server.py`, `tests/test_oauth21.py`: stopped trusting raw `X-Forwarded-For` headers by default in `_client_ip()` for OAuth login/DCR throttling and pruned stale orphan DCR clients older than 30 days (Issue `#9` `M6`, `REV-015`).
- `tool_registry.py`, `server.py`, `tests/test_phase0_security.py`: promoted `run_command` to `RiskTier.DESTRUCTIVE` and applied consistent output clipping to the `read_file` raw branch (Issue `#9` Low, `REV-018`).

### Linux/Wayland, Startup Auth & CI Hardening (`Batch B-004` / `REV-007`–`REV-010`)
- `platform_os.py`, `tests/test_linux_parity.py`: preserved and reconstructed `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`, `XDG_SESSION_TYPE`, and `XDG_CURRENT_DESKTOP` in Linux `gui_env()` and `ensure_display_env()` so Wayland clipboard (`wl-clipboard`) and desktop notifications (`notify-send`) work reliably under `systemd --user` while keeping `_SAFE_ENV_VARS` strict and secrets stripped (`REV-007`).
- `server.py`, `tests/test_auth.py`: added `_is_loopback_host()` and `validate_startup_auth_binding()` fail-closed guard in both `build_app()` and `__main__` to reject non-loopback `HOST` binds when authentication is disabled unless explicitly opted in via `GEMINI_AGENT_ALLOW_UNAUTH_NETWORK=1` (`REV-008`).
- `capabilities.py`, `tests/test_linux_parity.py`: removed the unused `mss` screenshot branch and made Wayland screenshot detection session-aware (requiring `grim` on pure Wayland and explicitly labeling `xwayland_*` fallbacks only when `DISPLAY` is also present) (`REV-009`).
- `requirements.txt`, `.github/workflows/security-gate.yml`: documented supported Python versions (`Windows 3.11–3.13; Linux 3.11–3.14`) and added `ubuntu-latest` Python `3.14` to the CI matrix (`REV-010`).

### Repository Hygiene & Documentation
- `.gitattributes`, `.gitignore`: normalized repository line endings (`* text=auto`, `*.sh text eol=lf`) and ignored local `promo-video/` assets.
- `docs/REVISIONS.md`, `docs/CURRENT-STATE.md`, `docs/NEXT-ACTIONS.md`, `docs/SESSION-LOG.md`: recorded `REV-005` released status, queued `REV-006`, logged and completed `B-004` (`REV-007`–`REV-010`), and updated state/session continuity docs for the Linux PC server setup.

## [1.7.0] — 2026-12-12

### OAuth 2.1 + PKCE `S256` Authentication (`#4`, `#5`)
- `oauth_server.py`, `server.py`, `admin.py`, `config.py`, `config.example.json`, `security.py`, `start.ps1`, `start.sh`, `README.md`, `tests/test_oauth21.py`: added standards-compliant **OAuth 2.1 + PKCE `S256`** authentication (`RFC 9728`, `RFC 8414`, `RFC 7591`, `RFC 9207`, `RFC 8707`, `RFC 7009`) as the default for new installations (`auth.mode = "oauth"`), featuring a zero-JS consent UI (PBKDF2-SHA256 login password or `admin-token.txt` + optional TOTP 2FA), rotating refresh tokens with concurrent-refresh grace and post-grace replay revocation, Admin OAuth grant/password management APIs, and Emergency Kill token revocation.
- `config.py`, `start.ps1`, `tests/test_package1_fresh_install.py`: added backward-compatible upgrade handling so existing pre-`v1.7.0` `config.json` files (containing `auth.token_file` without `auth.mode`) automatically preserve `auth.mode = "token"` without breaking existing static-token MCP connections.

### PowerShell Backtick Corruption Guard (`#6`, `#7`)
- `platform_os.py`, `process_supervisor.py`, `server.py`, `tools/jobs.py`, `agent_brain.py`, `gemini-web-skill/SKILL.md`, `tests/test_powershell_backtick_guard.py`: added a quote-aware PowerShell pre-execution lexer (`detect_powershell_backtick_risk`) and `ProcessSupervisor` enforcement to block unescaped Markdown inline-code spans and fenced code blocks inside double-quoted strings (`"..."`) and expandable here-strings (`@"..."@`), paired with proactive agent quoting guidance.

### Watchdog Hot-Reload & Windows Subprocess Stability (`#8`)
- `admin.py`, `watchdog.py`, `tests/test_tailscale_isolation.py`: synced `logs/runtime.json` on Dashboard config save/reset, removed `tunnel.expose` from `RESTART_REQUIRED_PATHS`, and added `config.json` mtime-based hot-reloading in `watchdog.py` so `tunnel.expose` changes (`private` ↔ `public`) reconcile immediately without reverting Tailscale Funnel.
- `process_supervisor.py`, `platform_os.py`: prevented Windows PowerShell `stdin` hangs (`stdin=asyncio.subprocess.DEVNULL`, `-InputFormat None`) and preserved `PSMODULEPATH`, `APPDATA`, and `LOCALAPPDATA` in `filter_subprocess_env()`.

## [1.6.1] — 2026-12-10

### Bug Fixes
- `watchdog.py`: preserved `GEMINI_AGENT_TOKEN` when spawning/restarting `server.py` on Linux under sanitized `pos.gui_env()` (preventing `/<token>/mcp` HTTP 404 after full restarts while keeping other secrets stripped and leaving `spawn_admin()` sanitized).
- `tests/test_linux_parity.py`: added isolated regression checks verifying Linux `watchdog.spawn_server()` token forwarding, `os.environ` fallback, and `watchdog.spawn_admin()` secret isolation.

## [1.6.0] — 2026-12-08

### Security Defaults & Onboarding (`M7` / Package 1)
- `config.py`, `config.example.json`, `profiles.py`, `setup.ps1`, `setup.sh`, `web/index.html`, `web/app.js`: aligned fresh-install defaults and the `safe_coding` profile with least-privilege (`default_policy="deny"`, `require_approval=true`, `access_scope.mode="project"`, `allowed_projects=[]`, `tunnel.expose="private"`), added workspace onboarding guidance, and gated public Tailscale Funnel exposure on explicit opt-in consent while preserving existing user configs and tokens.

### Egress Proxy Reliability & Overload Protection (`M7` / Packages 2–3 + Post-Audit Fixes)
- `tools/egress_proxy.py`: fixed HTTP request-body framing across single-send, fragmented, and large payloads, enforced strict `Content-Length` / duplicate `Content-Length` / `Transfer-Encoding: chunked` (`400`/`501`) validation, and prevented forwarding of truncated client-disconnected bodies.
- `tools/egress_proxy.py`: added pre-thread `BoundedSemaphore(_MAX_CONNECTIONS=64)` admission control (`503 Service Unavailable`) and separate `time.monotonic()` idle deadlines across HTTP (`30s`), HTTPS `CONNECT` (`120s`), and WebSocket (`300s`) tunnels.
- `tools/egress_proxy.py`: added clean `SHUT_WR` half-close and bounded monotonic overload drain (`_OVERLOAD_DRAIN_DEADLINE=0.04s`, `_OVERLOAD_DRAIN_MAX_BYTES=65536`) in `_send_overload_503()` to prevent Windows Winsock RST (`WinError 10053`) without allowing slow-drip clients to block the accept loop.

### CI Matrix, Release Gate & Installer Supply Chain (`M7` / Packages 4–5)
- `.github/workflows/security-gate.yml`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `README.md`: extracted a shared reusable security-gate workflow run across Windows and Linux at the exact commit SHA and synchronized `README.md` Python version claims (`3.11 – 3.13`) with tested CI coverage.
- `.github/workflows/release.yml`, `install.ps1`, `install.sh`, `README.md`: pinned installers (`install.ps1`, `install.sh`, `install-windows.bat`) to stable release tags (removing mutable `main` fallbacks), added `SHA256SUMS.txt` generation and fail-closed verification before extraction, and added backup/preservation for existing user configs and tokens.

### Documentation, Migration Preview & Diagnostics (`M7` / Packages 6–7)
- `README.md`, `config.py`, `admin.py`, `web/index.html`, `web/app.js`: synchronized built-in MCP tool inventory (`62` Windows / `60` Linux), documented `write_template_file` and Windows-only UIA tools (`inspect_ui`, `click_element`), and added redacted v1-to-v2 Migration Preview with `409 stale_preview` fingerprint enforcement.
- `doctor.py`, `start.ps1`, `start.sh`, `.github/ISSUE_TEMPLATE/`: added strictly allowlisted, secret-redacted local diagnostic bundle generation (`doctor.py --bundle`, `start.ps1 -Bundle`, `start.sh --bundle`) with user-review prompt and added `bug_report.yml` / `mcp_disconnect.yml` GitHub Issue Forms.

## [1.5.2] — 2026-12-07

### Bug Fixes
- `config.example.json`: updated `"version": 1` to `"version": 2` (reported in Issue #1) so fresh installations are no longer stuck in pending-migration fail-closed mode (`tools_visible: 0`) after choosing a security profile.
- `release_gate.py`: enforced `config.example.json` `version == config.SCHEMA_VERSION` in `validate_config_example()` to prevent schema version drift in future releases.

## [1.5.1] — 2026-12-07

### Admin Dashboard Simplification & Realtime Logs
- `web/index.html`, `web/style.css`, `web/i18n.js`: consolidated sidebar navigation from 11 to 7 main tabs with sub-tabs (`Tools` → *Built-in Tools* / *External MCP*; `Security` → *Profiles & Scope* / *Guardrails & 2FA* / *Undo Stack*; `Workspace` → *Prompts & Memory* / *Scheduled Tasks* / *Gallery & Jobs*; `Logs` → *System Logs* / *Audit Log*) and removed duplicate controls (*Quick Controls* panel, sidebar *Restart Agent* button, duplicate *Security Profile* switcher in Tools, duplicate *Default Policy* selector in Settings, and duplicate `actions.log` option in System Logs).
- `web/app.js`: persisted active tab, sub-tab, and selected log file in `localStorage` and URL hash (`#<tab>/<subtab>`) so refreshing stays on the last opened view.
- `web/index.html`, `web/app.js`: added `Live (2s)` auto-refresh polling with `LIVE`/`PAUSED` status indicator and `Auto-scroll` in *System Logs*, plus live SSE row updates in *Audit Log*.

## [1.5.0] — 2026-12-07

### Prerelease & Cross-Platform CI Fixes (post `-rc.1`)
- `config.py`, `web/index.html`, `web/app.js`: prevented repeated `config.json.backup_v1_*` file creation during read-only pending-migration checks and added the Admin Dashboard `#migrationBanner` consent UI (`Accept v2 Migration` / `Keep v1 Config`).
- `start.ps1`: fixed `Get-PublicUrl` `$LASTEXITCODE` handling in PowerShell 5.1 so `start.ps1 -Status` accurately reports `PublicURL` and `PublicHealth`.
- `tests/test_guardrails.py`, `tests/test_phase8_context.py`, `tests/test_phase3.py`: resolved POSIX `/?` scope collision, Windows 8.3 short-path comparison, and cold `windows-latest` runner polling so `Cross-Platform CI` (`ubuntu-latest` + `windows-latest`) passes 100%.

### Restart Resilience & Observability (`M-INV` / `INC-008`)
- `server.py`: added `StatelessGetGuardMiddleware` (returns `405 Method Not Allowed`
  with `Allow: POST` for authenticated `GET /mcp` requests in `stateless_http=True`
  mode inside `BearerTokenMiddleware`), outermost secret-redacted
  `MCPRequestObservabilityMiddleware` logging timestamped `[http]` request status
  and latency without leaking raw tokens or `mcp-session-id` values, and PID-scoped
  graceful shutdown sentinel support (`logs/.graceful-stop-<pid>` + `logs/server.pid`).
- `start.sh` / `start.ps1`: separated non-disruptive process stop from Tailscale
  teardown during restarts, moved Tailscale/`venv` preflight checks before process
  stop, skipped redundant `already_configured` sleep, and drained `server.py`
  cleanly via sentinel before force-killing survivors.
- `watchdog.py` / `admin.py`: added active `/health` probe auto-recovery for wedged
  MCP server processes and `POST /api/control/restart_mcp` for MCP-only restarts
  without touching Tailscale Funnel; updated `README.md` restart troubleshooting notes.
- Added isolated regression suite `tests/test_restart_resilience.py`.

### Automated Testing, Legacy Isolation & Release Hardening (`M6`)
- `tests/_isolated_harness.py`: shared sandbox isolating all 9 legacy suites
  (`test_auth.py`, `test_tools.py`, `test_guardrails.py`, `test_phase3.py`–`test_phase7.py`)
  from production config/state by default while keeping explicit `--live` / `--live-mutate`
  opt-in.
- `release_gate.py`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`,
  `docs/RELEASE-CHECKLIST.md`: added automated pre-release validator (`config.example.json`
  schema, LF shell scripts, AST hygiene, SemVer tag matching, `"$TAG - Gemini Agent"`
  release title check, prerelease flag on `-rc`/`-alpha`/`-beta` tags) and cross-platform
  Windows/Linux CI matrix checks.

### Self-Diagnostic Mode (`M5`)
- `doctor.py`, `start.ps1` (`-Doctor`/`-Json`), `start.sh` (`--doctor`/`--json`):
  strictly read-only 6-category diagnostics (`System`, `Processes`, `Networking`,
  `Security`, `GUI`, `Endpoints`) with zero disk mutations and secret redaction.
- Added isolated regression suite `tests/test_doctor.py`.

### Linux Parity & Multi-Node Identity (`M4` / `INC-005`)
- `capabilities.py`, `config.py`, `server.py`, `admin.py`, `tools/context_tools.py`:
  added configurable `server.name` node identity (`WindowsPCAgent` / `LinuxPCAgent`),
  centralized capability detection across Windows/X11/Wayland/Headless, and identical
  capability gating across `list_tools()`, `call_tool()`, and Dashboard Tools UI.
- `install-autostart.sh`, `watchdog.py` (`--sync-runtime`), `platform_os.py`, `start.sh`,
  `web/*`: non-destructive Linux systemd user autostart (`--enable`/`--disable`/
  `--status`/`--linger`), OS-aware Dashboard labels, and `Unavailable` tool badges.
- Added isolated regression suite `tests/test_linux_parity.py`.

### Gemini Web File-Writing Compatibility (`M3` / `INC-004`)
- `file_io.py`, `tools/files_ext.py`: added 62nd built-in tool `write_template_file`
  with strict non-secret local placeholders (`GPA_LOCAL_*`, `GPA_PUBLIC_BASE_URL`,
  validated `GPA_CUSTOM_*`), rejecting unknown placeholders and obfuscation codecs.
- Standardized cross-platform atomic file writes (`mkstemp` + `fsync` + `os.replace`),
  size caps (`server.max_write_bytes`), CRLF/LF preservation, and Undo snapshots across
  file-writing tools; added `tests/test_file_writing_compat.py`.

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

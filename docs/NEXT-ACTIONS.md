# Next Actions — Gemini PC Agent

1. **[PR Triage & `v1.9.0` Release Prep]**
   - Core **External MCP Hardening** (`a7d0808`) and **Linux `systemd` lifecycle / watchdog lock / `Restart MCP` UI** (`platform_os.py`, `watchdog.py`, `admin.py`, `start.sh`, `web/`, `tests/test_restart_resilience.py`) are implemented locally on `main` under `## [Unreleased]`.
   - Confirm Gemini Web connector behavior on the clean single-watchdog `systemd` service; capture any exact UI error message if Gemini Web still reports disconnected before altering `stateless_http`/`json_response`.
   - Track author responses on **PR `#11`** (`@Dapbyte`): split persistent sessions / `tools/word_com.py` if still planned (core hardening blockers are now addressed on `main`).
   - Track author response on **PR `#10`** (`@utsmanrahman-cyber`): rebase/split or close pending Linux secret-leak fix (`if not pos.IS_WINDOWS:`), Windows-only `orca.exe` removal, and English/i18n UI strings.
2. **[Optional Cross-Platform Enhancements]**
   - Strengthen explicit Windows ACL checks/enforcement for sensitive runtime files outside `%USERPROFILE%`.
   - Evaluate adding a native `spectacle` screenshot backend in `platform_os.py` and `capabilities.py` for KDE Plasma Wayland hosts (currently falls back to `xwayland_pillow`).

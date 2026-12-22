# Next Actions — Gemini PC Agent

1. **[PR Triage & `v1.9.0` Release Prep]**
   - Core **External MCP Hardening** (`tools/mcp_bridge.py`, `tool_registry.py`, `security.py`, `server.py`, `admin.py`, `web/`, `tests/test_external_mcp_hardening.py`) is implemented locally on `main` under `## [Unreleased]`.
   - Track author responses on **PR `#11`** (`@Dapbyte`): split persistent sessions / `tools/word_com.py` if still planned (core hardening blockers are now addressed on `main`).
   - Track author response on **PR `#10`** (`@utsmanrahman-cyber`): rebase/split or close pending Linux secret-leak fix (`if not pos.IS_WINDOWS:`), Windows-only `orca.exe` removal, and English/i18n UI strings.
2. **[Optional Cross-Platform Enhancements]**
   - Strengthen explicit Windows ACL checks/enforcement for sensitive runtime files outside `%USERPROFILE%`.
   - Evaluate adding a native `spectacle` screenshot backend in `platform_os.py` and `capabilities.py` for KDE Plasma Wayland hosts (currently falls back to `xwayland_pillow`).

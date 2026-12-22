# Next Actions — Gemini PC Agent

1. **[PR Triage & `v1.9.0` Planning]**
   - Track author responses on **PR `#11`** (`@Dapbyte`): split External MCP Hardening from `tools/word_com.py` for `v1.9.0`, enforce fail-closed external command confinement, and write explicit `deny` overrides for `all_deny` (`scope="external"`).
   - Track author response on **PR `#10`** (`@utsmanrahman-cyber`): rebase/split or close pending Linux secret-leak fix (`if not pos.IS_WINDOWS:`), Windows-only `orca.exe` removal, and English/i18n UI strings.
2. **[Optional Linux/KDE Enhancement]**
   - Evaluate adding a native `spectacle` screenshot backend in `platform_os.py` and `capabilities.py` for KDE Plasma Wayland hosts (currently falls back to `xwayland_pillow`).

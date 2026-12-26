# Next Actions — Gemini PC Agent

1. **[PR Triage & `v1.9.0` Release Prep]**
   - Issues `#17`, `#18`, `#20`, and `#21` are implemented locally on `main` under `## [Unreleased]` (`tests/test_issue_batch_fixes.py` wired into CI); push & prepare `v1.9.0` once ready.
   - Track author response on **PR `#22`** (`@sep-zxy`, Fixes `#19`, `CHANGES_REQUESTED` posted `2026-12-26`).
   - Core **External MCP Hardening** (`a7d0808`), **Linux `systemd` lifecycle / watchdog lock / `Restart MCP` UI** (`1c2e34f`), and **Tailscale Funnel multi-IP doctor / idempotent teardown** (`966fe67`) are pushed on `origin/main` under `## [Unreleased]`.
   - Track author responses on **PR `#11`** (`@Dapbyte`): split persistent sessions / `tools/word_com.py` if still planned (core hardening blockers are now addressed on `main`).
   - Track author response on **PR `#10`** (`@utsmanrahman-cyber`): rebase/split or close pending Linux secret-leak fix (`if not pos.IS_WINDOWS:`), Windows-only `orca.exe` removal, and English/i18n UI strings.
2. **[Optional Cross-Platform Enhancements]**
   - Strengthen explicit Windows ACL checks/enforcement for sensitive runtime files outside `%USERPROFILE%`.
   - Evaluate adding a native `spectacle` screenshot backend in `platform_os.py` and `capabilities.py` for KDE Plasma Wayland hosts (currently falls back to `xwayland_pillow`).

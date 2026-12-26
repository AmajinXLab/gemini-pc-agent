# Next Actions — Gemini PC Agent

1. **[PR Triage & `v1.9.0` Release Prep]**
   - Issues `#17`, `#18`, `#20`, and `#21` are pushed on `origin/main` (`5501321`, Windows CI test fix `8e26049`, Cross-Platform CI `9/9` PASS run `#51953246265`); update comments posted and issues kept open pending reporter verification.
   - **Windows ACL Parity & KDE Wayland `spectacle` Screenshot Backend** implemented locally on `main` under `## [Unreleased]`.
   - Track author updates on **PR `#22`** (`@sep-zxy`, Fixes `#19`): author replied `2026-12-26` confirming `filter_subprocess_env()`, input sanitization, standalone `unittest`, and CI wiring are in progress.
   - Core **External MCP Hardening** (`a7d0808`), **Linux `systemd` lifecycle / watchdog lock / `Restart MCP` UI** (`1c2e34f`), and **Tailscale Funnel multi-IP doctor / idempotent teardown** (`966fe67`) are pushed on `origin/main` under `## [Unreleased]`.
   - Track author responses on **PR `#11`** (`@Dapbyte`): split persistent sessions / `tools/word_com.py` if still planned (core hardening blockers are now addressed on `main`).
   - Track author response on **PR `#10`** (`@utsmanrahman-cyber`): rebase/split or close pending Linux secret-leak fix (`if not pos.IS_WINDOWS:`), Windows-only `orca.exe` removal, and English/i18n UI strings.
2. **[Release Milestone]**
   - Wait for **PR `#22`** (`#19`) and reporter verification on `#17`/`#18`/`#20`/`#21`, then bump `VERSION` and cut `v1.9.0`.

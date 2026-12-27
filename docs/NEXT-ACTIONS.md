# Next Actions — Gemini PC Agent

1. **[Release Milestone — `v1.9.0` Ready]**
   - **PR `#22`** (`@sep-zxy`, Fixes `#19`) passed Cross-Platform CI `9/9` (`#51976386286`) and was squash-merged into `origin/main` (`b38ceea`); **Issue `#19` is closed (`completed`)**.
   - Issues `#17`, `#18`, `#19`, and `#20` are all fixed and **closed as `completed`**.
   - Issue `#21` is fixed on `origin/main` (`5501321`/`8e26049`, CI `9/9` PASS) and remains open pending optional `@bear9907` confirmation.
   - **Windows ACL Parity & KDE Wayland `spectacle` Screenshot Backend** (`35f8040`/`f18f08e`, CI `9/9` PASS run `#51958168512`), **External MCP Hardening** (`a7d0808`), **Linux `systemd` lifecycle / watchdog lock / `Restart MCP` UI** (`1c2e34f`), and **Tailscale Funnel multi-IP doctor / idempotent teardown** (`966fe67`) are all pushed on `origin/main` under `## [Unreleased]`.
   - When ready, push local doc commits, bump `VERSION` to `1.9.0`, and publish `v1.9.0 - Gemini Agent`.
2. **[Stale PR Triage (Optional)]**
   - Decide whether to keep waiting on or close **PR `#11`** (`@Dapbyte`: split persistent sessions / `tools/word_com.py` if still planned; core hardening blockers are already on `main`) and **PR `#10`** (`@utsmanrahman-cyber`: inactive since `2026-12-21`).

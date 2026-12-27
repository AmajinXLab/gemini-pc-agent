# Next Actions — Gemini PC Agent

1. **[Post-`v1.9.0` Follow-Up]**
   - **`v1.9.0`** (`v1.9.0 - Gemini Agent`) released (`2026-12-27`), bundling post-`v1.8.2` security/token hardening, External MCP Hardening, Linux `systemd` lifecycle / watchdog lock / `Restart MCP` UI, Tailscale Funnel diagnostics, fixes for Issues `#17`–`#21` (incl. PR `#22` squash-merge `b38ceea`), Windows ACL parity, and KDE Wayland `spectacle` screenshot backend.
   - Issue `#21` remains open pending optional `@bear9907` confirmation.
   - Optionally restart local `gemini-pc-agent.service` (with user permission) so `/health` reports `version=1.9.0` (live service remained uninterrupted during release cut).
2. **[Stale PR Triage (Optional)]**
   - Decide whether to keep waiting on or close **PR `#11`** (`@Dapbyte`: split persistent sessions / `tools/word_com.py` if still planned; core hardening blockers are already on `main`) and **PR `#10`** (`@utsmanrahman-cyber`: inactive since `2026-12-21`).

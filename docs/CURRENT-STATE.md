# Current State — Gemini PC Agent

- **Last Updated:** 2026-12-18
- **Active Workspace & Branch:** `~/Project-Program/Gemini-PC-Agent` (Linux PC server) / `D:\jalal\Project Program\Gemini-PC-Agent` (Windows) on `main` (`VERSION`: `1.8.0`, tag `v1.8.0`)
- **Linux Production Node:** `LinuxPCAgent` (`~/Project-Program/Gemini-PC-Agent`) — active on `127.0.0.1:8767` (MCP) & `127.0.0.1:8768` (Admin), exposed via Tailscale Funnel on HTTPS port `8443` (port `443` kept clear), with `systemd --user` login autostart enabled (`linger: yes`)
- **Completed Milestones:** `M0`–`M6`, `M-INV` (`v1.5.0`), Batch `B-001` (`v1.5.1`), Batch `B-002` (`v1.5.2`), `M7` (`v1.6.0`), Batch `B-003` (`v1.6.1`), `v1.7.0`, Batch `B-004`, **`v1.8.0` (`B-005a`, `B-005b`, `B-006`)**
- **Next Active Phase:** Post-`v1.8.0` CI/release workflow verification, GitHub Issues `#2`/`#9`/`#12` closure follow-up, and optional idle restart of the Linux live node
- **Revision Queue Summary:** `0 Queued`, `0 Planned`, `18 Done` (`REV-001`–`REV-018`, see [docs/REVISIONS.md](REVISIONS.md); all shipped through `v1.8.0`)
- **Latest Verification Status (`2026-12-18`):**
  - **Linux PC Server `.venv`:** Python `3.14.4` (`mcp==1.30.0`, `starlette==1.10.0`, `uvicorn==0.55.0`, `playwright==1.65.3`, `pillow==13.0.0`), `pip check` clean.
  - **Test Suites:** `30/30` test suites in `tests/` **PASS** (`FAIL=0`, including `tests/test_compact_output.py` `22/22 PASS`), `release_gate.py --tag v1.8.0` **PASS**, `node --check web/app.js` **OK**.
  - **Repo Hygiene:** `.gitattributes` normalized (`* text=auto`, `*.sh text eol=lf`), `promo-video/` ignored in `.gitignore`, Desktop shortcuts (`Start`, `Status`, `Stop`) installed.
  - **Diagnostics & Browser:** `doctor.py` `PASS=18, WARN=1, FAIL=0` (`token_permissions` `0o600` PASS, `gui_backends` PASS with `wl-clipboard` & `wmctrl`, Playwright Chromium headless launch verified).
  - **Codex CLI Read-Only Review & Batch `B-004` (`2026-12-18`):** All 4 verified findings (`REV-007`–`REV-010`) implemented and verified locally (`compileall`, `release_gate.py` `PASS`, `29/29` test suites `PASS`, `doctor.py` `PASS=18, WARN=1, FAIL=0` reporting `screenshot=xwayland_pillow`).
  - `Cross-Platform CI` (`#48991813981` on `main` `3f318d3`): **PASS** (`8/8` jobs across Windows & Ubuntu Python `3.11`–`3.13`, including `Browser SSRF`).
- **Active Blockers:** None.
- **Pending User Actions:** None.

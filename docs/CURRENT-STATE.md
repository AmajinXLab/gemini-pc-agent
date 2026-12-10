# Current State — Gemini PC Agent

- **Last Updated:** 2026-12-10
- **Active Workspace & Branch:** `D:\jalal\Project Program\Gemini-PC-Agent` (Windows) / `/media/jalaludinamd/7207-C16B/Project Program/Gemini-PC-Agent` (Linux shared drive) on `main` (`28321d7` = `v1.6.0` **RELEASED**; local working tree prepared for **`v1.6.1`** Linux watchdog token hotfix, uncommitted)
- **Linux Production Node:** `linux-jalaludinamd` (`~/gemini-pc-agent`) manually updated by user with local `watchdog.py` token-preservation patch active & verified (`tools_visible=60`)
- **Completed Milestones:** `M0`–`M6`, `M-INV` (`v1.5.0`), Batch `B-001` (`v1.5.1`), Batch `B-002` (`v1.5.2`), `M7` (`v1.6.0`), Batch `B-003` (`v1.6.1` hotfix prepared locally, pending commit/release)
- **Next Active Phase:** **Commit & Release `v1.6.1` Hotfix** (and optional M7 Worktree Cleanup; both require explicit user authorization)
- **Revision Queue Summary:** `0 Queued`, `0 Planned`, `5 Done` (`REV-001`–`REV-005`, see [docs/REVISIONS.md](REVISIONS.md))
- **Latest Verification Status (`v1.6.0` / `28321d7`):**
  - `Cross-Platform CI` (`#48053763811` on `main`): **PASS** (`8/8` jobs across Windows & Ubuntu Python `3.11`–`3.13`, including Linux `Browser SSRF`)
  - `Release Assets` (`#48055814345` on tag `v1.6.0`): **PASS** (`10/10` jobs: `Resolve Tag & Commit SHA`, `8/8` `Full Security & Cross-Platform Gate`, `Build & Attach Installer Assets`)
  - GitHub Release `v1.6.0 - Gemini Agent` (`https://github.com/AmajinXLab/gemini-pc-agent/releases/tag/v1.6.0`): **PUBLISHED** (`6` assets: `5` payload files + `SHA256SUMS.txt` verified `ALL_SHA256_MATCH=True`)
  - `v1.5.2` (`e212215`) baseline checks (`release_gate.py`, `test_release_gate.py`, `test_phase0_security.py`, `test_auth.py`): **PASS**
  - `Windows Relocation Check (2026-12-10)` at `D:\jalal\Project Program\Gemini-PC-Agent`: `.venv` (`Python 3.12.10`, `mcp==1.30.0`) and `.\start.ps1 -Doctor` verified (`Overall: WARN`, `PASS=18, WARN=1, FAIL=0`; only `WARN` is `tailscale_tunnel` `owned_match` on port 443 while `public_tunnel_health` returns `HTTP 200`).
- **Active Blockers:** None.
- **Pending User Decisions:**
  - Authorize production deployment of `v1.6.0` (not yet performed) and/or M7 worktree cleanup (`D:\jalal\Gemini-PC-Agent-wt-m7-p1`).

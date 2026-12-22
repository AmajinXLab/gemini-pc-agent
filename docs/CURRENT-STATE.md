# Current State — Gemini PC Agent

- **Last Updated:** 2026-12-22
- **Active Workspace & Branch:** `~/src/gemini-pc-agent` (Linux PC server & CachyOS Linux) / `D:\jalal\Project Program\Gemini-PC-Agent` (Windows) on `main` (`VERSION`: `1.8.2`, tag `v1.8.2` + post-`v1.8.2` runtime-token hardening & test-isolation fixes)
- **Linux Production Node:** `LinuxPCAgent` (`~/src/gemini-pc-agent`; assets & history archived at `~/Project-Program/Gemini-PC-Agent-Archive`) — active on `127.0.0.1:8767` (MCP) & `127.0.0.1:8768` (Admin), exposed via Tailscale Funnel on HTTPS port `8443` (port `443` kept clear), with `systemd --user` login autostart enabled (`linger: yes`)
- **Completed Milestones:** `M0`–`M6`, `M-INV` (`v1.5.0`), Batch `B-001` (`v1.5.1`), Batch `B-002` (`v1.5.2`), `M7` (`v1.6.0`), Batch `B-003` (`v1.6.1`), `v1.7.0`, Batch `B-004`, `v1.8.0` (`B-005a`, `B-005b`, `B-006`), `v1.8.1` (`B-007`), **`v1.8.2` (Linux `systemd` `WorkingDirectory=` & watchdog PID ownership)**
- **Next Active Phase:** Follow-up on open PRs `#10` & `#11` (`CHANGES_REQUESTED`) and `v1.9.0` planning (External MCP Hardening)
- **Revision Queue Summary:** `0 Queued`, `0 Planned`, `21 Done` (`REV-001`–`REV-021`, see [docs/REVISIONS.md](REVISIONS.md); all shipped through `v1.8.1`)
- **Latest Verification Status (`2026-12-22`):**
  - **`Cross-Platform CI` & `Release Assets` (on `main` / tag `v1.8.2`, `e6c9d3f`):** **PASS** (`v1.8.2 - Gemini Agent` published with 6 verified assets; GitHub Private Vulnerability Reporting enabled).
  - **Post-`v1.8.2` Security & Test Isolation Hardening (`2026-12-22`, Linux PC Server `.venv` Python `3.14.4`):** Removed plaintext MCP token from `logs/runtime.json` and `start.sh` CLI argv (`watchdog.load_mcp_token()` reads `secret-token.txt` directly; atomic `0600` POSIX mode in `security._write_json_atomic(..., mode=0o600)` & `start.sh`; live `logs/runtime.json` synced to `0600` without token); isolated `watchdog.LOG_FILE` / `security.ACTION_LOG` across `test_linux_parity.py`, `test_tailscale_isolation.py`, `test_symlink_junction_containment.py`, and tracked `logs/watchdog.log` in `_isolated_harness.py`; added `requirements-dev.txt` wired into `security-gate.yml`. Verified: `29/29` direct suites **PASS** (`1` pytest-only browser suite skipped cleanly without dev deps), `ZERO_PROD_LOG_DELTA=PASS`, `release_gate.py` **PASS**, `doctor.py` **PASS** (`PASS=18, WARN=1, FAIL=0`).
  - **Local CachyOS Linux `.venv` (Python `3.14.10`):** `14` core/security/platform test suites **PASS** (`FAIL=0`), `release_gate.py --tag v1.8.1` **PASS**.
  - **GitHub Tracker:** `0` open issues (`#13`, `#14`, `#15` closed), `2` open PRs (`#10`, `#11`, both `CHANGES_REQUESTED` with post-`v1.8.1` follow-up comments).
- **Active Blockers:** None.
- **Pending User Actions:** None.

# Next Actions — Gemini PC Agent

1. **[Decision Gate — Option B Review]** Decide whether to:
   - Proceed directly to **Milestone `M5` (Self-Diagnostic Mode `--doctor` / `-Doctor`, `T-018`–`T-019`)** inside `D:\jalal\Gemini-PC-Agent-wt-phase1`, OR
   - Merge `M0`–`M4` (`phase1-security-hardening`) to `main` and cut release **`v1.5.0`** (`T-005` / `G7`) first.
2. **[Priority 1 — Milestone M5 (`T-018`)]** Build strictly read-only diagnostics module (`doctor.py`) covering 6 categories (`System`, `Processes`, `Networking`, `Security`, `GUI`, `Endpoints`) with structured `PASS`/`WARN`/`FAIL` output and zero secret leaks.
3. **[Priority 2 — Milestone M5 (`T-019`)]** Wire `--doctor` / `-Doctor` into `start.sh` and `start.ps1` with zero side effects on Tailscale, processes, or configuration files.
4. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

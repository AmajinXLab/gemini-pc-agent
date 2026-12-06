# Next Actions — Gemini PC Agent

1. **[Decision Gate — Option B Review]** Decide whether to:
   - Proceed directly to **Milestone `M2` (Process Supervisor & Non-Blocking Execution)** inside `D:\jalal\Gemini-PC-Agent-wt-phase1`, OR
   - Merge `M0 + M1` (`phase1-security-hardening`) to `main` and cut release **`v1.5.0`** (`T-005` / `G7`) first.
2. **[Priority 1 — Milestone M2 (`T-009`)]** Design and implement shared `process_supervisor.py` using `asyncio.create_subprocess_exec` + process-tree termination (Windows Job Objects `KILL_ON_JOB_CLOSE` + Linux `SIGTERM` → `SIGKILL`) to eliminate hanging commands (`INC-002`).
3. **[Priority 2 — Milestone M2 (`T-010`, `T-011`)]** Wire async stdout/stderr log streaming, bounded memory, and `server.sync_command_soft_timeout` (~12s) with automatic `job_id` handoff (`INC-003`).
4. **[Priority 3 — Milestone M2 (`T-012`)]** Route Watchdog scheduled tasks and Dashboard task/template/rerun executions through the Process Supervisor while keeping all Phase 0 security enforcement intact (`INC-006`).
5. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

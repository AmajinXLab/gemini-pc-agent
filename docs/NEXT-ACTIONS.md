# Next Actions — Gemini PC Agent

1. **[Priority 1 — Milestone M1 (`T-006`)]** Review `config.py`, `watchdog.py`, `start.ps1`, `start.sh`, and `stop.*` Tailscale handling inside `D:\jalal\Gemini-PC-Agent-wt-phase1` and design/implement the fixture-driven JSON status parser + pre-flight conflict detector (`INC-001`).
2. **[Priority 2 — Milestone M1 (`T-007`)]** Add `tunnel.https_port` (`443` | `8443` | `10000`) and `tunnel.force_overwrite` (`false`) schema/config support, explicit `--https=<port> 127.0.0.1:<target>` spawning, ownership-verified teardown, and accurate `public-url.txt` formatting.
3. **[Priority 3 — Milestone M1 (`T-008`)]** Wire Settings UI & Admin API to expose HTTPS port selection, conflict status, and explicit `force_overwrite` consent, backed by an isolated `tests/test_tailscale_isolation.py` fixture suite.
4. **[Deferred Release Gate (`T-005` / `G7`)]** Hold merge/release of `phase1-security-hardening` into `main` until `M1` passes Gate `G6` or the user explicitly requests an earlier release (`ADR-002`).
5. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

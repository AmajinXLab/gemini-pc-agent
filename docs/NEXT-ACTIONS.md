# Next Actions — Gemini PC Agent

1. **[Decision Gate — Option B Review]** Decide whether to:
   - Proceed directly to **Milestone `M6` (Automated Testing, Legacy Isolation & Release Hardening, `T-020`–`T-022`)** inside `D:\jalal\Gemini-PC-Agent-wt-phase1`, OR
   - Merge `M0`–`M5` (`phase1-security-hardening`) to `main` and cut release **`v1.5.0`** (`T-005` / `G7`) first.
2. **[Priority 1 — Milestone M6 (`T-020`)]** Isolate the 8 mutating legacy test suites (`test_auth.py`, `test_tools.py`, `test_guardrails.py`, `test_phase3.py`, `test_phase4.py`, `test_phase5.py`, `test_phase6a.py`, `test_phase6b.py`, `test_phase7.py`) from live workspace runtime state by default with explicit live opt-in.
3. **[Priority 2 — Milestone M6 (`T-021`–`T-022`)]** Expand `.github/workflows/ci.yml` across `ubuntu-latest` + `windows-latest` (`install.sh`, `config.example.json` schema validation, lint) and harden release gate (`VERSION == tag`, `-rc` check, release workflow CI gate).
4. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

# Next Actions — Gemini PC Agent

1. **[Decision Gate — Option B Review]** Decide whether to:
   - Proceed directly to **Milestone `M3` (Gemini Web File-Writing Compatibility, `T-013`–`T-014`)** inside `D:\jalal\Gemini-PC-Agent-wt-phase1`, OR
   - Merge `M0 + M1 + M2` (`phase1-security-hardening`) to `main` and cut release **`v1.5.0`** (`T-005` / `G7`) first.
2. **[Priority 1 — Milestone M3 (`T-013`)]** Implement dedicated `write_template_file` tool with strictly allowlisted non-secret local placeholders (e.g., `{{GPA_LOCAL_AGENT_URL}}`), rejecting unknown placeholders and prohibiting Base64 obfuscation or env expansion (`INC-004`).
3. **[Priority 2 — Milestone M3 (`T-014`)]** Standardize atomic file writes (`temp` + `os.replace`) across file-writing tools (`server.py`, `tools/files_ext.py`, `tools/productivity.py`, `tools/obsidian.py`), preserving Undo snapshots, UTF-8/line-ending handling, and redaction.
4. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

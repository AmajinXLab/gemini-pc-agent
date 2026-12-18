# Next Actions — Gemini PC Agent

1. **[Post-`v1.8.0` Release & GitHub Follow-Up]**
   - Monitor GitHub Actions (`Release Assets` and `security-gate`) on tag `v1.8.0` (`https://github.com/AmajinXLab/gemini-pc-agent/actions`).
   - Publish GitHub Release `v1.8.0 - Gemini Agent` (once `Release Assets` attaches installers or via `releases/new`), reply on Issues `#2`, `#9`, and `#12` referencing `v1.8.0`, and close resolved issues.
   - Enable GitHub Private Vulnerability Reporting under repository security settings.
2. **[Live Node Maintenance]**
   - Restart the Linux MCP/watchdog service during an idle window (when no active Gemini Web session is running) to activate `v1.8.0` fixes in runtime.

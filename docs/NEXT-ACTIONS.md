# Next Actions — Gemini PC Agent

1. **[Deploy `v1.5.0` to Linux Node (Optional)]**
   - Deploy cleanly from GitHub Release `v1.5.0` onto `<linux-deploy-dir>` (never edit source directly on Linux) and run `./start.sh --doctor` and `./start.sh --status`.
2. **[Optional Local Windows Refresh]**
   - Run `.\start.ps1` when ready outside an active Gemini Web session to refresh local `/health` version string to `1.5.0`.
3. **[Optional Track (`T-023`)]** Isolated non-production Gemini Web trace on a separate funnel port remains opt-in per user approval.

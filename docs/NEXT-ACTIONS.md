# Next Actions — Gemini PC Agent

1. **[Push `main` to GitHub (Pending User Approval)]**
   - `M7` (`P1`–`P7` + 2 post-audit fixes) is locally integrated on `main` and prepared for `v1.6.0` (`VERSION` + `CHANGELOG.md` + `docs/`). Push `main` (without tag) when ready.
2. **[Verify Hosted GitHub Actions CI]**
   - Confirm `Cross-Platform CI` (`ci.yml` / `security-gate.yml`) passes on both Windows and Linux (including Linux `tests/test_browser_ssrf_runtime.py`).
3. **[Tag & Verify `v1.6.0` Release Assets]**
   - Create and push tag `v1.6.0` only after hosted CI on `main` is green, then verify GitHub Release `v1.6.0 - Gemini Agent` and attached `SHA256SUMS.txt`, archives, and `install-windows.bat`.
4. **[Optional Local Windows Refresh]**
   - Run `.\start.ps1` outside an active Gemini Web session when ready to refresh local Windows `/health` to `1.6.0`.

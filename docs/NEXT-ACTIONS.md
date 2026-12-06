# Next Actions — Gemini PC Agent

1. **[Verify `v1.5.0-rc.1` CI & Prerelease Assets (`T-022`)]**
   - Confirm `Cross-Platform CI` (`ubuntu-latest` + `windows-latest`) and `Release Assets` (`v1.5.0-rc.1 - Gemini Agent` prerelease) finish green on GitHub Actions.
   - Verify local Windows runtime (`start.ps1 -Doctor`, `start.ps1 -Status`, `/health`) and optionally test `./start.sh --doctor` on Linux staging before promoting `v1.5.0`.
2. **[Promote Stable `v1.5.0`]**
   - After `-rc.1` verification succeeds, bump `VERSION` to `1.5.0`, update `CHANGELOG.md`, run `python release_gate.py --tag v1.5.0`, tag `v1.5.0`, and deploy from GitHub Releases to Windows & Linux.
3. **[Optional Track (`T-023`)]** Isolated non-production Gemini Web trace on a separate funnel port remains opt-in per user approval.

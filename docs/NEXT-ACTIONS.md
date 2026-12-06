# Next Actions — Gemini PC Agent

1. **[Decision Gate — `G7` Merge & Release Readiness (`T-005`, `T-022`)]**
   All engineering milestones **`M0`–`M6`** are complete and verified on branch `phase1-security-hardening` in `D:\jalal\Gemini-PC-Agent-wt-phase1` (21/21 test suites green locally). Decide next action:
   - **Merge & Release Candidate (`v1.5.0-rc.1`):** Merge to `main` cleanly (keeping unrelated local files in `D:\jalal\Gemini-PC-Agent` untouched), bump `VERSION` + `CHANGELOG.md`, push `main` + `-rc` tag to verify `Cross-Platform CI` (`ubuntu-latest` + `windows-latest`) and `.github/workflows/release.yml` pre-release assets; OR
   - **Direct Release (`v1.5.0`):** Merge to `main`, verify CI green, tag `v1.5.0` (`v1.5.0 - Gemini Agent`), push, and deploy updated release cleanly on Windows & Linux.
2. **[Release Checklist Reference]** Follow [docs/RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md) and run `python release_gate.py --tag v<VERSION>` before tagging.
3. **[Blocked Track (`T-023`)]** Keep `INC-008` paused unless user authorizes controlled restart reproduction outside an active Gemini Web session.

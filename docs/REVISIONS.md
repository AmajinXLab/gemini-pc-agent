# Revisions Log — Gemini PC Agent

> Protocol: Log all user change requests or UI/UX/behavior revisions here as `Queued` first (no immediate coding). Ask if there are more revisions, draft one consolidated batch plan (`Planned`), obtain explicit user approval, then implement, verify, and update to `Done`.

## Revision Queue & History

| ID | Date | Area / Screen | Revision Summary | Batch Ref | Status | Verification / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| REV-001 | 2026-12-07 | Admin Dashboard (`web/`) | Simplify & deduplicate dashboard into 7 main tabs with sub-tabs (remove Quick Controls, duplicate Restart/Check Public/Security Profile/Default Policy/actions.log) | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`, `tests/test_auth.py` `Failures: 0`); uncommitted. |
| REV-002 | 2026-12-07 | Admin Dashboard (`web/app.js`) | Persist active tab, sub-tab, and selected log file in `localStorage` + URL hash across page refresh | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`); uncommitted. |
| REV-003 | 2026-12-07 | Logs Tab (`web/index.html`, `web/app.js`) | Add realtime live auto-refresh (2s polling + auto-scroll for System Logs, live SSE append for Audit Log) | B-001 | Done | Verified locally (`node --check`, DOM ID check `MISSING: []`); uncommitted. |

**Allowed Statuses:** `Queued` | `Planned` | `In Progress` | `Done` | `Deferred` | `Rejected`

---

## Consolidated Batch Plans

### Batch `B-001` — Admin Dashboard Simplification & Realtime Logs
- **Items**: `REV-001`, `REV-002`, `REV-003`
- **Files**: `web/index.html`, `web/app.js`, `web/style.css`, `web/i18n.js`
- **Status**: `Done` (implemented & verified locally; awaiting user confirmation before commit/push/deploy).

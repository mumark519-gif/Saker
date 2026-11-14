# Implementation Tracker

Updated: 2026-11-14 (enterprise UX pass)

| Workstream | Status |
|---|---|
| Dual Agent + IDE + shared engine | PASS |
| Cloud lease worker | PASS |
| Enterprise homepage + competitor surface narrative | PASS (original copy) |
| Individual vs Business pricing + matrix + FAQ API | PASS |
| Auth screens (signup audience + terms) | PASS |
| Settings sidebar (models/plans/usage/skills/marketplace/MCP/…) | PASS |
| Marketplace + skills APIs | PASS (first-party; not Open VSX) |
| Credit wallet + ledger | PASS |
| Tauri desktop scaffold | PARTIAL |
| Full Cursor/Claude/Codex feature-for-feature parity | NOT CLAIMED |
| Open VSX / signed marketplace proxy | NOT IMPLEMENTED |
| Live payment / AI keys / Docker / SSO / SCIM | BLOCKED |
| Windows installer artifact | BLOCKED (no rustc) |
| Playwright E2E | NOT IMPLEMENTED |

## Verification executed this milestone

- `pytest tests` — green (includes credits/plans)
- `npm run build` (apps/web) — success
- `npm test` (vitest) — run in same session

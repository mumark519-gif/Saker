# Falcon AI session handoff — 2026-11-02

## Baseline established

- Working tree: `D:\Falcon-AI` (canonical cleaned project; **no git remote/history** in this checkout).
- Broken local `.venv` (Python 3.14 path deleted) was recreated with **Python 3.12.10**.
- Node.js was missing from PATH; LTS install started via winget for frontend verification.
- Official docs still correctly mark the product **not production-launch-ready**. Public target date 31 Oct 2026 is past; work continues toward a dependable release cut.

## Architecture (current)

- **Backend:** FastAPI monolith (`app/main.py`), SQLAlchemy models, Alembic migrations through `0047`.
- **Cognition:** Own Module + orchestrator + model router; dual skill orchestrator also present.
- **Execution:** Work (`work_core`) + coding kernel v1 (`work_kernel_v1`) drained by `scripts/worker.py`; scheduler in `scripts/scheduler.py`.
- **Frontend:** React 18 + Vite hash SPA; Falcon AI / Falcon Code shells; Work/Finance/News/Maps surfaces.

## Completed this session

1. Mounted `preferences` router on root app and `/v1`.
2. Injected account custom instructions into chat Own Module system context (skipped for incognito).
3. Wired Customize/Settings UI + API client for custom instructions.
4. Fixed chat topbar title (was always “New conversation”).
5. Wired ProductView Search button to the existing command palette.
6. Added Customize nav entries for Agents and Instructions.
7. Added Falcon Code brand switcher (Falcon AI / Falcon Code) in Code shell.
8. Restored Python 3.12.10 venv and Node.js 26.13.0 toolchains.
9. Added backend tests: `tests/test_preferences_api.py`, `tests/test_chat_custom_instructions.py`.
10. Verified: `compileall` exit 0; focused backend prefs/auth **7 passed**; Work core/pickup/pause/worker **65 passed**; coding kernel v1 **36 passed**; frontend **365 passed**; production build **passed**.

## Changed files

- `app/main.py`
- `app/api/v1.py`
- `app/services/chat_service.py`
- `frontend/src/lib/api.ts`
- `frontend/src/components/ChatView.tsx`
- `frontend/src/components/ProductView.tsx`
- `frontend/src/components/CodeView.tsx`
- `frontend/src/app/App.tsx`
- `frontend/src/styles/foundation.css`
- `frontend/tests/codeProductShell.test.mjs`
- `tests/test_preferences_api.py`
- `tests/test_chat_custom_instructions.py`
- `docs/SESSION_HANDOFF_2026-11-02.md`
- `docs/COMPLETION_MATRIX_CURRENT.md`
- `RELEASE_STATUS.md`

## Continued this session (same day)

11. Local API smoke: `.env` PostgreSQL was unreachable — used SQLite override at `.test-tmp/falcon-smoke.db` + `alembic stamp head`.
12. Verified `/system/health` 200, `/system/ready` 200 (after stamp), providers include openai; worker `--once` exit 0.
13. Authenticated smoke: prefs save, Maps `configured=false`, News `configured=false`, connectors honest (GitHub `live_pat`, others `catalog_only`).
14. Live OpenAI chat hit **429**; previously Falcon Core template answered silently — fixed provider failover so cloud outages no longer fall through to Falcon template.
15. Falcon Code → Runs/Connectors keeps a return bridge (`codeBridge` bar).
16. Evidence: `test_provider_failover` **5 passed**; Code bridge/shell frontend tests **2 passed**.
17. Fixed registration storing `email="None"` string (unique constraint collisions); email is optional/NULL.

## Local E2E completed

- Added `scripts/local_e2e.py`, `scripts/dev_local.ps1`, Postgres connect timeout.
- Full local slice **PASSED** (see `docs/E2E_ACCEPTANCE_2026-11-02.md`).
- Milestone ZIP: `releases/falcon-ai-e2e-20261102-162434.zip`.

## Immediate next executable tasks

1. Restore reachable PostgreSQL (or standardize local SQLite override in operator docs).
2. Configure News RSS + Mapbox + Finance keys for live module smoke.
3. Run hosted CI / full backend aggregate on a frozen commit.
4. Maps basemap + remaining OAuth connectors only when credentials exist.
5. Production deploy rehearsal (TLS, Redis, backups, rollback).

## Highest-risk release blockers (unchanged externally)

- Live providers / credentials (models, Tavily, Alpha Vantage, Mapbox, News RSS, Stripe).
- Production Postgres + Redis + object storage + TLS + monitoring.
- Hosted CI never run on this checkout.
- Real browser booking / multi-system Work journeys.
- Sandboxed Falcon Code Docker acceptance.
- Incomplete AgentTask → Work migration.

## Do not

- Claim launch readiness from unit tests alone.
- Simulate bookings/payments/connectors.
- Commit or archive secrets / `.env` / virtualenvs.

# Falcon AI — cleaned working baseline

This is the handoff baseline for future work. The repository was cleaned from the uploaded archive dated 2026-10-18; it is not represented as fully production-ready.

## Cleanup performed

- Excluded Git internal data, installed dependencies, compiled frontend output, Python bytecode/caches, generated maps, and the local `.env` from the delivery archive.
- Removed the generated `tests/test_falcon.db` database.
- Removed an empty root `package-lock.json` that described no packages; the frontend lockfile remains authoritative for the Vite app.
- Removed duplicate/stale CloudFront state snapshots, including `frontend/cf-full.json`, which was byte-identical to `frontend/cloudfront-config.json`, plus backup/current/update snapshots. Keep deployment environment state outside the application source tree.
- Preserved source code, tests, migrations, active frontend/mobile/desktop/extension source, configuration templates, and historical audit notes.
- Added `docs/FALCON_MASTER_PLAN.md` as the canonical product and architecture plan. Historical completion reports are evidence from their own dates, not proof of current release readiness.

## Verification attempted in the available environment

- Python `compileall` for `app` and `migrations`: **passed**.
- Focused pytest suite: **blocked at collection** because the environment lacks the declared `redis` package and network access prevented installing it. The test suite has therefore not passed in this environment.
- Frontend production build: **blocked** because dependency installation did not complete correctly and TypeScript could not resolve installed `@types` packages. This is an environment/dependency-install blocker, not a verified source-level TypeScript diagnosis.
- Live model providers, OAuth connectors, Stripe, market-data entitlements, Maps API, browser execution, cloud workers and production deployment were not exercised; they require credentials and target-environment verification.

## First commands on a developer machine

Backend (PowerShell):

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Set a strong local SECRET_KEY and only the provider keys you actually use.
python -m compileall -q app migrations
$env:PYTHONPATH = "."
python -m pytest -q
```

Frontend (PowerShell):

```powershell
cd frontend
npm ci
npm test
npm run build
npm run dev
```

Run migrations and configure PostgreSQL/Redis and provider secrets as documented in `infra/DEPLOYMENT.md` before attempting a production deployment. Do not copy real secrets into an issue, prompt, source file, or ZIP.

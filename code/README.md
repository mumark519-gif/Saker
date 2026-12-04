# Saker Code

Saker Code is a coding agent and IDE that proves its work. When the agent finishes a change, Saker Code runs the project's tests itself as an independent final check. A task counts as **proven** only if that check exits 0 and did not modify source files. If the check fails, the agent gets the failure back and repairs the code (up to two cycles); it is told never to weaken or delete tests.

- Set the check per task with `verify_command` in the task context, or let Saker Code detect it (`npm test`, `pytest`, `go test`, `cargo test`).
- Without a test command or a sandbox, the result is recorded as "could not run the check", never as passed.
- Implementation: `apps/api/app/agent/proof.py`; tests: `tests/test_proof_of_done.py`.

Saker Code is one of the two Saker products from Falcon, alongside **Saker Work** for non-coding tasks. Product names live in `apps/web/src/brand.ts`. Internal identifiers such as the `.saker/` project folder are unchanged so existing projects keep working.

## Deploy

Saker Code runs as three services from this repository:

| Service | How | Notes |
| --- | --- | --- |
| API | `Dockerfile` (root) | Runs migrations then uvicorn. Needs `DATABASE_URL`, `APP_SECRET_KEY`, provider keys. |
| Worker | same image, `python apps/worker/worker.py` | Set `CLOUD_EXECUTION_ENABLED=true`, same database. |
| Web + website | `apps/web/Dockerfile` | nginx serves the app and the shared Saker website, and forwards `/api/` to `SAKER_CODE_API_UPSTREAM`. Build args: `VITE_SAKER_WORK_URL`, `VITE_SAKER_WORK_API_URL`. |

Set `APP_BASE_URL` and `CORS_ORIGINS` to the web address, `COOKIE_SECURE=true` behind HTTPS, and `BILLING_PROVIDER=paddle` with the Paddle keys and price ids to turn on checkout (see `deploy/README.md`). Agent proof of done runs tests in the sandbox, so the worker host needs Docker (`SANDBOX_ENABLED=true`); without it, proofs are recorded as "could not run the check".

AI-powered coding platform: background agents in the browser, a desktop IDE, autonomous agents, multi-model orchestration, sandboxed execution, GitHub integration, and subscriptions.

## Stack

- **Web:** Vite + React + TypeScript + Monaco (`/app` + marketing site)
- **Desktop:** Tauri 2 (`apps/desktop`) — Windows first
- **API:** FastAPI + SQLAlchemy + Alembic
- **DB:** PostgreSQL
- **Worker:** Python cloud agent job runner (leases)
- **Billing:** Plan catalog + credit ledger (payments fail-closed)
- **Sandbox:** Docker (fail closed if unavailable)
- **Deploy:** Railway (primary); Vercel optional for static web after `vercel link`

## Quick start

```powershell
copy .env.example .env
docker compose -f infra/docker/docker-compose.yml up -d
python -m venv .venv
.\.venv\Scripts\activate
pip install -r apps/api/requirements.txt
$env:PYTHONPATH="apps/api"
alembic -c apps/api/alembic.ini upgrade head
uvicorn app.main:app --reload --app-dir apps/api --port 8000
```

```powershell
cd apps/web
npm install
npm run dev
```

```powershell
# Required for cloud-autonomous tasks (browser-independent)
$env:PYTHONPATH="apps/api"
$env:DATABASE_URL="postgresql+psycopg://saker:saker@127.0.0.1:5432/saker"
python apps/worker/worker.py
```

Agent/IDE tasks are **queued in Postgres** and executed by the worker. Closing the browser does not stop a claimed task.

## CLI

```powershell
$env:PYTHONPATH="apps/cli;apps/api"
python -m saker_cli login
python -m saker_cli agent "Your goal" -p <PROJECT_UUID>
```

See [apps/cli/README.md](apps/cli/README.md).

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)

## License

Proprietary — all rights reserved unless otherwise stated.

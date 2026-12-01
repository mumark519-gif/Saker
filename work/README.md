# Saker Work

Saker Work is the part of Saker that does everyday work and proves it's done: research, reports, documents, email and calendar tasks.

- **Work**: Saker plans the task and finishes it on its own, stopping only for decisions that need you.
- **Cowork**: Saker shows each step before it runs. Approve it, steer it with guidance, or take over.
- **Switch any time**: the switch at the top of the app changes how a task continues from its next step. Safety approvals required by policy always stay.
- **Proof of work**: a task counts as done only when every step has stored evidence and the result passes an independent check. Each verified task gets a receipt you can share, and the Proof page shows your proven success rate.
- **Only verified work counts**: the monthly allowance counts proven tasks; tasks that fail verification are free.
- **Routines**: run the same task on a schedule, with proof for each run.

Software tasks belong to Saker Code, in `../code`.

## What's included

- FastAPI backend: durable Work runs, approvals, routines, proof, project files, notifications, billing and security
- Anthropic, OpenAI, Google Gemini, xAI and OpenAI-compatible providers with failover
- React/Vite frontend (`frontend/`)
- Alembic migrations, Docker and Kubernetes deployment files, automated tests

## Local setup

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, configure the provider(s) you want to use, then:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm ci
npm run build
npm run dev
```

## Verification

```bash
python -m compileall -q app tests migrations
python -m pytest -q
cd frontend
npm test
npm run build
```

The test suite uses mocked provider calls where appropriate, so it does not require paid API credits.

## Production

See [`infra/DEPLOYMENT.md`](infra/DEPLOYMENT.md). The included Docker stack provisions PostgreSQL, runs Alembic migrations, starts Saker Work as a non-root user and exposes health/readiness endpoints.

Before production:

- set a strong `SECRET_KEY`
- set explicit `CORS_ORIGINS`
- configure provider credentials through a secret manager
- use persistent storage for uploaded documents
- configure TLS and backups
- monitor database/provider/queue health

## Scope boundary

Saker Work is a platform and orchestration layer on top of commercial AI models. It does **not** include a proprietary foundation model. Building a frontier model requires separate model architecture, datasets, training infrastructure, evaluation and model-serving work.

## Platform implementation

The current source includes durable projects/tasks, approvals and worker/scheduler processes, versioned `/api/v1`, API-key authentication, account verification/reset/MFA/session controls, billing checkout/webhook contracts, admin endpoints and S3 or local file storage. See `docs/api.md` and `docs/API_VERSIONING.md`.

### Local verification

```bash
PYTHONPATH=. pytest -q
alembic upgrade head
cd frontend && npm ci && npm run build
```

The final frontend build and real integrations require the deployment environment and credentials described in `.env.example`.

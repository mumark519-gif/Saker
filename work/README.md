# Falcon Work

Falcon Work is an AI agent that does real tasks for you and proves they're done.

- **Work for me**: Falcon plans the task and finishes it on its own. It stops only for decisions that need you (for example, acting on a website or with your accounts).
- **Work with me**: Falcon shows each step before it runs. Approve it, steer it with guidance, or stop it.
- **Switch at any time**: the mode switch at the top of the app changes how a run continues from its next step. Switching to *Work for me* releases only the reviews that *Work with me* added. Safety approvals required by policy always stay.
- **Proof of work**: a task counts as done only when every step has stored evidence and the result passes an independent check. Each verified run gets a receipt, and the Proof page shows your proven success rate.
- **Steer mid-run**: guidance you add applies to every remaining step.
- **Routines**: run the same task on a schedule, with proof for each run.

Software engineering lives in the sibling product, **Falcon Build** (the Kernel AI repository). Falcon Work routes repository changes there instead of editing code itself.

## What's included

- FastAPI backend: durable Work runs, approvals, routines, proof, project files, notifications, billing and security
- OpenAI, Anthropic, Gemini, Kimi and OpenAI-compatible providers with failover
- React/Vite frontend (`frontend/`) with the Falcon Work interface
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

See [`infra/DEPLOYMENT.md`](infra/DEPLOYMENT.md). The included Docker stack provisions PostgreSQL, runs Alembic migrations, starts Falcon as a non-root user and exposes health/readiness endpoints.

Before production:

- set a strong `SECRET_KEY`
- set explicit `CORS_ORIGINS`
- configure provider credentials through a secret manager
- use persistent storage for uploaded documents
- configure TLS and backups
- monitor database/provider/queue health

## Scope boundary

This repository is the Falcon Work platform and orchestration layer. It does **not** contain a trained proprietary Falcon foundation model. Building a frontier model requires separate model architecture, datasets, training infrastructure, evaluation and model-serving work.

## Platform implementation

The current source includes durable projects/tasks, approvals and worker/scheduler processes, versioned `/api/v1`, API-key authentication, account verification/reset/MFA/session controls, billing checkout/webhook contracts, admin endpoints, S3/local file storage, CLI and SDK foundations, and mobile/desktop client surfaces. See `docs/IMPLEMENTATION_STATUS.md` and `docs/API_VERSIONING.md`.

### Local verification

```bash
PYTHONPATH=. pytest -q
alembic upgrade head
cd frontend && npm ci && npm run build
```

The final frontend build and real integrations require the deployment environment and credentials described in `.env.example`.

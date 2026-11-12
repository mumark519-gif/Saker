# Kernel AI

AI-powered coding platform: browser IDE, autonomous agents, multi-model orchestration, sandboxed execution, GitHub integration, and subscriptions.

## Stack

- **Web:** Vite + React + TypeScript + Monaco
- **API:** FastAPI + SQLAlchemy + Alembic
- **DB:** PostgreSQL
- **Worker:** Python agent job runner
- **Sandbox:** Docker (fail closed if unavailable)
- **Deploy:** Railway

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
$env:PYTHONPATH="apps/api"
python apps/worker/worker.py
```

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Acceptance](docs/ACCEPTANCE_CRITERIA.md)
- [Repository audit](docs/REPOSITORY_AUDIT.md)

## License

Proprietary — all rights reserved unless otherwise stated.

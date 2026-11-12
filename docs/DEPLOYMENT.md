# Kernel AI — Deployment

## Target

- Hosting: Railway
- Database: Managed PostgreSQL
- Optional: Redis for rate limits / job queues
- Sandbox: Docker-capable environment or dedicated sandbox service
- TLS: HTTPS via Railway / custom domain

## Local development

```powershell
cd "d:\KERNEL AI"
copy .env.example .env
docker compose -f infra/docker/docker-compose.yml up -d
python -m venv .venv
.\.venv\Scripts\activate
pip install -r apps/api/requirements.txt
$env:PYTHONPATH="apps/api"
alembic -c apps/api/alembic.ini upgrade head
uvicorn app.main:app --reload --app-dir apps/api --port 8000
# other terminal
cd apps/web
npm install
npm run dev
# worker
$env:PYTHONPATH="apps/api"
python apps/worker/worker.py
```

## Railway

1. Create Railway project; attach PostgreSQL.
2. Set environment variables from `.env.example`.
3. Deploy API service from Dockerfile (`apps/api` or root multi-stage).
4. Deploy worker service with same image, start command `python apps/worker/worker.py`.
5. Deploy web as static (Vite build) or Node preview; point `VITE_API_URL` to API.
6. Run migrations on release: `alembic upgrade head`.
7. Configure custom domain DNS → Railway; verify HTTPS.

## Health

- `GET /health` — liveness
- `GET /ready` — DB connectivity + critical config readiness

## Rollback

- Railway redeploy previous deployment
- Database: restore from managed backup; do not auto-downgrade destructive migrations without a plan

## Backup / recovery

- Enable Railway/Postgres automated backups
- Workspace files: persistent volume or object storage (document when configured)

## Production checklist

- [ ] Domain resolves
- [ ] HTTPS works
- [ ] Frontend loads
- [ ] API health/ready pass
- [ ] DB migrations applied
- [ ] Registration/login work
- [ ] AI providers configured and tested
- [ ] Sandbox isolated (Docker)
- [ ] GitHub integration tested with real credentials
- [ ] Billing adapter configured or explicitly blocked
- [ ] Logs and error handling verified

**Do not claim public launch solely because a deploy command succeeded.**

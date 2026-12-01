# Falcon on Google Cloud (Cloud Run + Cloud SQL)

**Status:** runbook only. This repository does **not** contain Terraform apply credentials or a completed Cloud Run deployment. Do not treat this document as proof of a live GCP environment.

## Target architecture

| Component | GCP service | Notes |
|---|---|---|
| API | Cloud Run (HTTP) | Image from `infra/docker/Dockerfile`; `/system/ready` health |
| Worker | Cloud Run (always-on or min instances ≥1) | `python -m scripts.worker` |
| Scheduler | Cloud Run (always-on) | `python -m scripts.scheduler` |
| Database | Cloud SQL PostgreSQL 17 | `DATABASE_URL` via Auth Proxy / Unix socket |
| Rate limits | Memorystore Redis | `RATE_LIMIT_REDIS_URL` required in production |
| Secrets | Secret Manager | `SECRET_KEY`, provider API keys, Stripe, OAuth |
| Artifacts | Cloud Storage (S3-compatible or add GCS backend) | Prefer shared bucket for multi-instance |
| Images | Artifact Registry | CI push |
| Logs / metrics | Cloud Logging + Monitoring | Alert on ready failures and stale heartbeats |

## Preconditions

1. GCP project with billing enabled.
2. APIs: Cloud Run, Cloud SQL Admin, Secret Manager, Artifact Registry, VPC Access, Redis (Memorystore).
3. Operator secrets matching `.env.example` (models, Finance, News feeds, Mapbox, Stripe as needed).
4. Custom domain + managed SSL for `PUBLIC_BASE_URL` and OAuth callbacks.

## Recommended rollout order

1. Provision Cloud SQL + Memorystore; store connection URLs in Secret Manager.
2. Build and push API/worker images to Artifact Registry.
3. Run Alembic as a Cloud Run Job (`alembic upgrade head`) against Cloud SQL.
4. Deploy API with `--min-instances=1`, Redis, and production `APP_ENV=production`.
5. Confirm `GET /system/ready` returns 200.
6. Deploy worker and scheduler with the same secrets and a shared artifact store.
7. Point DNS / HTTPS load balancer at Cloud Run; set `CORS_ORIGINS` to the HTTPS frontend origin.
8. Deploy frontend (`Dockerfile.frontend`) or host SPA on Cloud Storage + CDN with same-origin API proxy.
9. Smoke: register/login, chat, Work create/run, Finance (if key), Maps (if token), GitHub connect (if entitled).

## What this repo will not fake

- No invented Cloud Run service URLs.
- No Terraform state or project IDs committed.
- Booking remains unavailable until a licensed partner adapter is implemented and credentials exist.
- Catalog connectors (Slack, Notion, …) remain catalog-only until OAuth + action clients land.

## Local production-like alternative

Until GCP is provisioned, use the verified single-host path:

```bash
cd infra/docker
# export SECRET_KEY POSTGRES_PASSWORD CORS_ORIGINS and provider keys
docker compose up --build
```

See `infra/DEPLOYMENT.md`.

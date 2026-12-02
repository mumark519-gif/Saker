# Deploying Saker

One host runs everything: the website, Saker Work and Saker Code, with HTTPS from Let's Encrypt.

## What you need

- A Linux server with Docker and Docker Compose (4 vCPU and 8 GB RAM is a comfortable start).
- Three DNS records pointing at it: the site (`saker.ai`), `code.saker.ai` and `work.saker.ai`.
- At least one model provider key (Anthropic by default).

## First deploy

```bash
git clone https://github.com/mumark519-gif/Saker.git && cd Saker
cp deploy/.env.example deploy/.env      # fill in every value
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Generate the secrets with `openssl rand -hex 32` (one each for `POSTGRES_PASSWORD`, `WORK_SECRET_KEY`, `CODE_SECRET_KEY` and `SAKER_INTERNAL_TOKEN`).

Caddy requests certificates on first start. Database migrations run automatically: Saker Work through the `work-migrate` service, Saker Code when `code-api` starts.

## Billing

One Saker plan covers both products. Saker Code runs checkout and keeps the subscription (set `CODE_BILLING_PROVIDER=stripe` and the Stripe keys). Saker Work reads each person's plan from Saker Code by verified email over the internal network, using `SAKER_INTERNAL_TOKEN`. People must use the same verified email in both apps.

## Updating

```bash
git pull
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

## Operations

- **Logs:** `docker compose -f deploy/docker-compose.yml logs -f work-api code-api`
- **Health:** `https://work.saker.ai/api/system/ready`, `https://code.saker.ai/ready`, and the public page at `https://saker.ai/status`
- **Backups:** back up the `postgres_data` volume daily, for example `docker compose exec postgres pg_dumpall -U saker | gzip > saker-$(date +%F).sql.gz`, and copy it off the server. Saker Work's restore procedure is in `work/docs/RUNBOOK.md`.
- **Scaling out:** each product also ships its own deployment files (`work/infra` for Kubernetes, Terraform and GCP; `code/railway.toml` for Railway) when you outgrow one host.

## Before going live

Work through [`LAUNCH.md`](../LAUNCH.md): legal review, Google verification, payments, and a hosted sandbox for Saker Code agents (`CODE_SANDBOX_ENABLED`).

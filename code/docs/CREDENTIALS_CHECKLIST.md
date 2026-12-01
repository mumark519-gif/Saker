# Kernel AI — Credentials & Environment Checklist

Copy `.env.example` → `.env`. Never commit secrets. Live verification is **BLOCKED** until the relevant values are set and tested.

## Core (required for local app)

| Variable | Purpose | Status when empty |
|---|---|---|
| `APP_SECRET_KEY` | Sessions, CSRF, token vault | Weak default — change before any shared deploy |
| `DATABASE_URL` | Postgres (`kernel:kernel@127.0.0.1:5432/kernel` matches compose) | With `ALLOW_SQLITE_DEV=true` (default), API falls back to `data/kernel_dev.db` if Postgres is down — **dev only** |
| `ALLOW_SQLITE_DEV` | Explicit SQLite fallback | Must be `false` in production |
| `REDIS_URL` | Optional OAuth state / future cache | Unused for queue (Postgres leases) |

**Start Postgres:** `docker compose -f infra/docker/docker-compose.yml up -d`

## Sandbox / fleet

| Variable | Purpose |
|---|---|
| `SANDBOX_ENABLED` | Fail closed when false or Docker missing |
| `SANDBOX_IMAGE` | Default `kernel-sandbox:local` |
| `SANDBOX_TIMEOUT_SECONDS` | One-shot command timeout |
| `SANDBOX_MEMORY` / `SANDBOX_CPUS` / `SANDBOX_PIDS_LIMIT` / `SANDBOX_NETWORK` | Fleet resource limits |
| `FLEET_IDLE_TTL_SECONDS` / `FLEET_MAX_PER_USER` | Persistent sandbox lifecycle |

**Build image:** `pwsh scripts/build_sandbox_image.ps1` (or `docker build -t kernel-sandbox:local -f infra/docker/sandbox/Dockerfile infra/docker/sandbox`)

## AI providers (live E2E)

| Variable | Provider |
|---|---|
| `OPENAI_API_KEY` | OpenAI |
| `ANTHROPIC_API_KEY` | Anthropic |
| `GOOGLE_API_KEY` | Gemini |
| `XAI_API_KEY` | xAI Grok |

Without keys: registry marks models unconfigured; adapters raise honest `ProviderError`. Run live tests: `pytest -m live` only when keys exist.

## GitHub

| Variable | Purpose |
|---|---|
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | OAuth app |
| `GITHUB_REDIRECT_URI` | Callback URL |
| `GITHUB_WEBHOOK_SECRET` | HMAC verify for `POST /api/github/webhook` |

Without OAuth: connect/import return 503. Commit/push/branches/issues need a connected account.

## Billing (Stripe)

| Variable | Purpose |
|---|---|
| `BILLING_PROVIDER` | `none` \| `stripe` |
| `STRIPE_SECRET_KEY` | Server secret |
| `STRIPE_WEBHOOK_SECRET` | Webhook signing |
| `STRIPE_PRICE_PRO` / `STRIPE_PRICE_MAX` / `STRIPE_PRICE_ULTRA` | Price IDs |

`BILLING_PROVIDER=none` → checkout 503 (no fake success). Live webhook verification **BLOCKED** until Stripe CLI/dashboard endpoint is configured.

## Worker

| Variable | Purpose |
|---|---|
| `KERNEL_WORKER_ID` | Optional unique worker id |
| `WORKER_LEASE_SECONDS` / `WORKER_HEARTBEAT_SECONDS` / `WORKER_MAX_ATTEMPTS` | Lease recovery |
| `CLOUD_EXECUTION_ENABLED` | Cloud agent enqueue |

Run: `python apps/worker/worker.py` with `PYTHONPATH=apps/api`.

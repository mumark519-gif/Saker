# Deploying Saker on Railway

Railway is the quickest way to go live. One limit: Railway can't start the locked-down test
containers that Saker Code uses for proof of done, so on Railway agent test runs show as
"untested" rather than "proven". Move to a Docker server (see `README.md`) when you want proofs.

Expected cost on the Hobby plan: about $20–30 a month for light traffic.

## Services

Create one Railway project from the GitHub repo `mumark519-gif/Saker`, with these seven services:

| Service | Source | Root directory | Dockerfile path | Volume |
| --- | --- | --- | --- | --- |
| `work-db` | Railway Postgres | | | built in |
| `code-db` | Railway Postgres | | | built in |
| `redis` | Railway Redis | | | built in |
| `work` | GitHub repo | `/work` | `infra/docker/Dockerfile` | `/app/data` |
| `work-web` | GitHub repo | `/work` | `infra/docker/Dockerfile.frontend` | |
| `code` | GitHub repo | `/code` | `Dockerfile` | `/data` |
| `code-web` | GitHub repo | `/code` | `apps/web/Dockerfile` | |

Set these in each service's settings (there is deliberately no `railway.toml`, because Railway
would apply one file to every service that shares a root directory):

- `work` start command (API, task worker and scheduler in one service so they share the volume):
  `sh -c 'alembic upgrade head || exit 1; (while true; do python -m scripts.worker; sleep 3; done) & (while true; do python -m scripts.scheduler; sleep 3; done) & exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}'`,
  healthcheck `/system/ready`.
- `code` start command (API and agent worker in one service):
  `sh -c 'alembic -c apps/api/alembic.ini upgrade head || exit 1; (while true; do python apps/worker/worker.py; sleep 3; done) & exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}'`,
  healthcheck `/health`.
- `work-web` and `code-web`: no start command, healthcheck `/healthz`.


Give `work-web` and `code-web` public domains on port 8080. `work` and `code` stay private.
Point your domains with custom domains in Railway: `work.saker.llc` → `work-web`,
`saker.llc` and `code.saker.llc` → `code-web`.

## Variables

Generate each secret with `openssl rand -hex 32`. `${{...}}` are Railway references.
Replace the domains with yours, or with the `*.up.railway.app` domains Railway gives you.

### Shared (project variables)

```
SAKER_INTERNAL_TOKEN=<secret>
ANTHROPIC_API_KEY=<your key>
```

### `work`

```
APP_ENV=production
PORT=8000
RAILWAY_RUN_UID=0
SECRET_KEY=<secret>
DATABASE_URL=postgresql+psycopg://${{work-db.PGUSER}}:${{work-db.PGPASSWORD}}@${{work-db.PGHOST}}:${{work-db.PGPORT}}/${{work-db.PGDATABASE}}
RATE_LIMIT_REDIS_URL=${{redis.REDIS_URL}}
TRUSTED_PROXY_HOPS=1
PUBLIC_BASE_URL=https://work.saker.llc
OAUTH_CALLBACK_BASE_URL=https://work.saker.llc/api
CORS_ORIGINS=https://work.saker.llc,https://saker.llc
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=${{shared.ANTHROPIC_API_KEY}}
SAKER_INTERNAL_TOKEN=${{shared.SAKER_INTERNAL_TOKEN}}
SAKER_BILLING_API_URL=http://code.railway.internal:8000
SAKER_CODE_PUBLIC_URL=https://code.saker.llc
FALCON_INLINE_TASK_EXECUTION=false
```

Railway's Hobby plan blocks outgoing SMTP, so send email through Resend's API: add a shared
`RESEND_API_KEY` and set `SMTP_FROM=Saker <hello@your-domain>` on `work` and `code`.

Add Google/GitHub sign-in, Tavily and `SENTRY_DSN` the same way as in `.env.example`.
For Saker in Slack, add `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET` and `SLACK_SIGNING_SECRET` to `work` (see README.md → Slack).

### `work-web`

```
PORT=8080
WORK_API_UPSTREAM=http://work.railway.internal:8000
VITE_SAKER_CODE_URL=https://code.saker.llc
VITE_SAKER_SITE_URL=https://saker.llc
```

### `code`

```
APP_ENV=production
PORT=8000
RAILWAY_RUN_UID=0
APP_SECRET_KEY=<secret>
DATABASE_URL=postgresql+psycopg://${{code-db.PGUSER}}:${{code-db.PGPASSWORD}}@${{code-db.PGHOST}}:${{code-db.PGPORT}}/${{code-db.PGDATABASE}}
REDIS_URL=${{redis.REDIS_URL}}/1
APP_BASE_URL=https://code.saker.llc
API_BASE_URL=https://code.saker.llc
SAKER_WORK_URL=https://work.saker.llc
CORS_ORIGINS=https://code.saker.llc,https://saker.llc
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
CLOUD_EXECUTION_ENABLED=true
SANDBOX_ENABLED=false
# Cloud computer per project (terminal, commands, tests, live previews). Railway can't
# run Docker, so this is what gives Saker Code a terminal. Get a key at e2b.dev.
E2B_API_KEY=${{shared.E2B_API_KEY}}
# Web search for Saker Code agents (the same key Saker Work uses). Optional.
TAVILY_API_KEY=${{shared.TAVILY_API_KEY}}
WORKSPACE_ROOT=/data/workspaces
MCP_STDIO_MODE=off
BILLING_PROVIDER=none
ANTHROPIC_API_KEY=${{shared.ANTHROPIC_API_KEY}}
SAKER_INTERNAL_TOKEN=${{shared.SAKER_INTERNAL_TOKEN}}
```

Add GitHub, Paddle, SMTP and `SENTRY_DSN` the same way as in `.env.example`
(`GITHUB_REDIRECT_URI=https://code.saker.llc/api/github/callback`).

### `code-web`

```
PORT=8080
SAKER_CODE_API_UPSTREAM=http://code.railway.internal:8000
VITE_SAKER_WORK_URL=https://work.saker.llc
VITE_SAKER_WORK_API_URL=https://work.saker.llc/api/v1
SAKER_SITE_URL=https://saker.llc
```

The `VITE_*` and `SAKER_SITE_URL` values are baked in at build time, so redeploy the web
services after changing them. Database migrations run each time `work` and `code` start.

## Nightly backups (free)

Railway's own backup schedules need the Pro plan. Instead, add an eighth service that runs once
a night, dumps both databases, encrypts them and emails them to you:

| Setting | Value |
| --- | --- |
| Source | GitHub repo, root directory `/deploy/backup` (uses its `Dockerfile`) |
| Cron schedule | `30 21 * * *` (02:30 in Pakistan) |
| Restart policy | Never |

Variables:

```
WORK_DATABASE_URL=${{work-db.DATABASE_URL}}
CODE_DATABASE_URL=${{code-db.DATABASE_URL}}
RESEND_API_KEY=${{shared.RESEND_API_KEY}}
BACKUP_PASSPHRASE=${{shared.BACKUP_PASSPHRASE}}
BACKUP_TO=you@example.com
BACKUP_FROM=Saker backups <backups@saker.llc>
```

Keep a copy of `BACKUP_PASSPHRASE` somewhere safe (a password manager): without it the backups
can't be opened. Restore steps are in every backup email and in `deploy/backup/backup.py`.

## Uptime alerts

`.github/workflows/uptime.yml` checks the sites every 15 minutes. When a check fails, GitHub emails
the repository owner.

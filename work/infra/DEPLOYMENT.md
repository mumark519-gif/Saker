# Saker Work deployment

## Local

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # Windows
alembic upgrade head
uvicorn app.main:app --reload
```

Run `python -m scripts.worker` in a second terminal and
`python -m scripts.scheduler` in a third when exercising Work Runs or
scheduled Missions locally. The API creates durable jobs; it no longer needs
the browser to keep an execution request open for general or coding Runs.

## Docker

```bash
cd infra/docker
docker compose up --build
```

The production frontend is exposed on port 8080 and proxies same-origin `/api/`
requests to the API. Port 8000 is retained for operator diagnostics and should
not be publicly exposed at the production edge. Set `POSTGRES_PASSWORD`, a strong `SECRET_KEY`,
and the exact HTTPS `CORS_ORIGINS` outside the compose file before starting it. Compose runs Alembic once in the
`falcon-migrate` job; the API, worker, and scheduler wait for it to finish
successfully. Do not run migrations separately from each replica. The shared
`falcon_data` volume holds local uploads for this single-host configuration;
back it up with PostgreSQL. Configure provider keys in environment variables
or a secrets manager before production use.

## Saker Work launch checklist

1. **Model provider.** Set at least one of `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
   `GOOGLE_API_KEY` or `KIMI_API_KEY` on the API, worker and scheduler.
2. **Public addresses.** `PUBLIC_BASE_URL` is the Saker Work frontend (Stripe and
   Google return here). `OAUTH_CALLBACK_BASE_URL` must reach the API.
   `CORS_ORIGINS` is the frontend origin.
3. **Payments.** Set `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` and the
   `STRIPE_PRO_PRICE_ID`, `STRIPE_MAX_PRICE_ID`, `STRIPE_BUSINESS_PRICE_ID`
   price ids. Point the Stripe webhook at `{API}/billing/webhook`. Without
   these, checkout fails closed and the Plan page says payment isn't set up.
4. **Google Workspace connector.** Create an OAuth client in Google Cloud,
   enable the Gmail, Google Calendar and Google Drive APIs, and add both
   redirect URIs: `{OAUTH_CALLBACK_BASE_URL}/account/oauth/google/callback`
   (sign-in) and `{OAUTH_CALLBACK_BASE_URL}/v1/connectors/google/callback`
   (connector). Set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`.
   Gmail read/send scopes are restricted: Google requires app verification
   (and a yearly security assessment) before the app can be used by the
   public. Until then, add testers to the OAuth consent screen.
5. **Frontend links.** Build the frontend with `VITE_SAKER_CODE_URL` (Saker
   Code) and `VITE_SAKER_SITE_URL` (the shared website).

The backend container image includes only runtime source, migrations, and worker
scripts. The separate frontend image builds the locked Vite source and copies
only `dist` plus its Nginx policy into the unprivileged runtime. `.env`, local data,
and tests are excluded from both runtime images. `/system/health` is process liveness; `/system/ready`
returns 503 if PostgreSQL or production Redis is unavailable. Point load
balancers at readiness, not liveness.
The worker and scheduler also write process heartbeats to PostgreSQL. A user
listed in `PLATFORM_ADMIN_USERS` can inspect `/admin/runtime`: `missing` means
no heartbeat has been observed, and `stale` means the latest is older than 60
seconds (worker) or 90 seconds (scheduler). `healthy` is false unless both are
fresh. Alert on this endpoint and investigate stale processes; freshness does
not prove that queued work is making progress. The endpoint does not expose
provider keys or job payloads.
Worker and scheduler processes each keep one renewal loop that writes their
current phase through an independent database session every 10 seconds,
including during long-running cycles. A stale state therefore means
renewal has stopped or its database write is failing, not merely that a job
has run longer than one polling interval.
For an external alerting runner with database access,
`python -m scripts.check_runtime_health` exits 0 only when both roles are
fresh, 1 for missing/stale/error, and 2 if the database check fails. It prints
role statuses only, not connection details. Run it from a trusted operator
environment and alert on any nonzero exit; this repo does not yet provision
the alert destination or on-call policy.
The shared image has an HTTP healthcheck for the API process. Compose replaces
that check for worker and scheduler containers with database heartbeat probes
scoped to the current container using `--local-container`. These containers set
`FALCON_RUNTIME_CONTAINER_IDENTITY=true`; another healthy replica cannot mask
their stale heartbeat. Keep one runtime role per container and do not assign
replicas a shared fixed hostname. Docker health status alone does not restart
an unhealthy container: configure operational alerting and replacement policy.
Do not interpret a fresh heartbeat as proof that scheduled jobs are progressing.

CI compiles and tests the backend, builds and tests the frontend, validates
Compose, and builds the deployment image. A passing CI build does not verify
cloud credentials, DNS/TLS, backups, migration execution against production
PostgreSQL, or an externally reachable deployment.

Mission owners may enable a bounded webhook with
`POST /work/missions/{id}/webhook` and `{"max_runs": N}`. The response contains
a one-time bearer token; store it in the external sender's secret store. Send
`X-Falcon-Webhook-Token` and a stable `X-Falcon-Event-ID` to
`POST /work/mission-hooks/{id}`. Repeating an event ID returns the same Run;
the body is never used as Work instructions. Reconfiguring rotates the token,
and `DELETE /work/missions/{id}/webhook` revokes it. Keep the endpoint behind
TLS and suitable perimeter controls; do not place the token in a URL or logs.
Versioned `/api/v1` authentication and Mission-hook requests use separate,
stricter rate-limit buckets; production requires the shared Redis limiter.

## Kubernetes manifests

The manifests under `infra/k8s` are release templates, not a complete production
cluster. They include frontend, API, migration, worker, scheduler, and shared artifact
storage workloads. Replace `falcon-ai:latest` in every manifest with the same immutable
image digest. Replace the `falcon-rwx` placeholder with a managed ReadWriteMany
storage class; API and worker must observe the same artifact bytes. Provision a `falcon-api-env` Secret containing at least
`APP_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `RATE_LIMIT_REDIS_URL`, and
explicit `CORS_ORIGINS`. Create a new migration Job for each release and wait
for its successful completion before applying or rolling out the API Deployment. The Deployment
has separate startup, liveness, and dependency-aware readiness probes. It
uses the same secret revision as the worker and scheduler. Runtime pods have
pod-specific database heartbeat probes, non-root identities, dropped Linux
capabilities, and bounded resources. Network policy, ingress/TLS, storage-class
provisioning, observability, image-signature policy, and operational backups
remain required before a production rollout. After rollout, complete a real
Work Run and prove its artifact survives API pod replacement.

## Production requirements

- PostgreSQL (the included compose file provides it for a single-host deployment).
- A strong `SECRET_KEY` stored in a secrets manager.
- Explicit `CORS_ORIGINS`; never use `*` for a credentialed production frontend.
- Provider API credentials stored outside source control.
- TLS termination through a reverse proxy/load balancer.
- Persistent object storage for uploaded documents in a multi-instance deployment.
- Redis is required by the API in production for atomic, cross-replica request
  and authentication rate limits. Set `RATE_LIMIT_REDIS_URL`; Falcon fails
  startup if it is absent and fails closed with HTTP 503 if Redis is unavailable.
- Set `TRUSTED_PROXY_HOPS` to the exact number of controlled load-balancer
  hops before Falcon will trust `X-Forwarded-For`; the default ignores it.
- Backups and restore testing for PostgreSQL and uploaded documents.

## Database recovery

### Release migration safeguards

Run Alembic through the single release migration job before starting the new
API, worker, or scheduler version. Take a database and file backup from a
quiesced window first, and rehearse restoration and upgrade on an isolated
copy. Do not use ORM `create_all` as a production migration substitute.

Revision `0043_schema_contract` adds the Chat-to-Project foreign key and aligns
indexes with the ORM. Before upgrading an existing database, run this read-only
check through a trusted database client without logging credentials or rows:

```sql
SELECT COUNT(*) AS orphaned_chat_projects
FROM chats c LEFT JOIN projects p ON c.project_id = p.id
WHERE c.project_id IS NOT NULL AND p.id IS NULL;
```

A nonzero count requires reviewed reconciliation against ownership and backup
evidence. The migration refuses these references; it does not delete chats,
invent projects, or detach project context automatically. Preserve linked
conversations when reconciling. Stop writes while checking and migrating so
concurrent requests cannot invalidate the preflight result. SQLite development
upgrades rebuild the Chat table; stop the API, worker, and scheduler and retain
a recoverable database copy before applying them.

After migration, verify the Alembic revision, account login, project-linked Chat
history, project deletion/detachment behavior, and worker pickup. Test downgrade
only on an isolated restored copy; a downgrade is not a backup or a guarantee
of data recovery. Automated SQLite tests cover fresh schema parity, rejection
of orphan references, linked conversation preservation, and an upgrade/
downgrade/upgrade cycle. PostgreSQL release migration and restored-production
data acceptance remain unverified until exercised against operator-provided
infrastructure; these tests are not production deployment evidence.

`scripts/postgres_recovery.py` provides `backup`, `verify`, and a guarded
`restore` using matching PostgreSQL client binaries. For example, with
`DATABASE_URL` already supplied securely by the environment, run
`python scripts/postgres_recovery.py backup /protected/falcon-YYYYMMDD.dump`,
then `python scripts/postgres_recovery.py verify /protected/falcon-YYYYMMDD.dump`.
The custom archive is paired with a SHA-256 manifest; the command refuses to
overwrite an existing backup. Store both outside the host with encryption,
restricted access, retention, and an off-site copy. Restore into a newly
created empty database with
`python scripts/postgres_recovery.py restore /protected/falcon-YYYYMMDD.dump --confirm-database NEW_DATABASE`.
It refuses to target the source database and does not drop or recreate existing
objects. Test restore and application
smoke checks before using this in an incident. This does not back up local
uploads in `falcon_data` or external object storage. For the Compose local
volume, stop writes and copy `/app/data` to a protected host directory, then
run `python scripts/local_storage_recovery.py backup /protected/falcon-data.tar.gz
--data-root /copied/data`. Verify with its `verify` action. Restore requires
an empty destination and `--confirm-empty`; it rejects symlinks and unsafe
archive paths. PostgreSQL and file backups must come from the same quiesced
window to preserve database/file consistency. S3 requires provider-native
versioning and a separately tested recovery plan. No live PostgreSQL or
volume restore has yet been verified in this checkout.
- Monitoring for API latency, provider errors, queue depth, storage, and database health.

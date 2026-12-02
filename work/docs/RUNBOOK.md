# Falcon production runbook

**Status:** operational template; no production deployment is certified by this document.  
**Last reviewed:** 2026-10-28

This runbook covers one Falcon release across frontend, API, worker, scheduler,
database, Redis and shared artifacts. Replace example names with approved environment
identifiers. Never paste credentials into commands, tickets, logs or evidence.

## Roles and stop conditions

The release operator may deploy an already approved immutable image and run the
approved migration. Database restoration, secret rotation, provider purchases,
DNS changes and rollback to a schema-incompatible version require the relevant
owner's authorization.

Stop the release when any of these is true:

- hosted CI did not pass for the exact commit/image;
- the API and frontend images are not pinned by digest across every workload;
- backup and artifact snapshot evidence do not share a quiesced boundary;
- migration rehearsal or restore verification failed;
- required secrets, PostgreSQL, Redis, RWX/object storage, TLS or monitoring are unavailable;
- `/system/ready` is not 200, schema is not current, or worker/scheduler heartbeats are not fresh;
- a controlled Work Run cannot complete with valid Proof and a downloadable artifact.

## Required configuration

Store configuration in the platform secret manager. Production startup rejects
weak session secrets, wildcard/non-HTTPS CORS origins and non-PostgreSQL database
URLs. Redis is mandatory for distributed rate limiting.

Minimum settings:

- `APP_ENV=production`
- random `SECRET_KEY` of at least 32 characters
- `DATABASE_URL` using `postgresql://` or `postgresql+psycopg://`
- `RATE_LIMIT_REDIS_URL`
- exact HTTPS `CORS_ORIGINS`
- exact `TRUSTED_PROXY_HOPS`
- `PUBLIC_BASE_URL` and `OAUTH_CALLBACK_BASE_URL` using the approved HTTPS domain
- shared `FILE_STORAGE_BACKEND` configuration, or the bound `falcon-data` RWX claim
- provider credentials only for enabled capabilities
- `FALCON_INLINE_TASK_EXECUTION=false`

Use the same secret revision for migration, API, worker and scheduler. Build the
frontend with the same-origin default `VITE_API_URL=/api/v1`; its Nginx boundary
proxies `/api/` to Falcon API. Confirm
provider entitlements separately; a configured key is not evidence of live,
licensed or real-time data.

## Release preparation

1. Record commit SHA, image digest, migration head and change approval.
2. Require the GitHub Actions backend, frontend, browser and container jobs to
   pass for that SHA. Preserve their JUnit/browser artifacts.
3. Scan the release source and image for secrets and critical dependencies.
4. Rehearse the migration on a restored, isolated copy of production data.
5. Quiesce writes for the final consistent backup window.
6. Create and verify the PostgreSQL backup:

   ```text
   python -m scripts.postgres_recovery backup /protected/falcon-YYYYMMDD.dump
   python -m scripts.postgres_recovery verify /protected/falcon-YYYYMMDD.dump
   ```

7. Snapshot the shared artifact store in the same window. For copied local
   storage, use `scripts.local_storage_recovery`; for S3/RWX storage, use the
   approved provider-native snapshot/versioning procedure.
8. Resume writes only after both backup receipts are durable and access-restricted.

## Kubernetes release order

The templates are in `infra/k8s`. Replace `falcon-ai:latest` and
`falcon-frontend:latest` with their approved immutable image digests and replace
`falcon-rwx` with the approved managed storage class.

1. Confirm PostgreSQL, Redis, storage, ingress/TLS, a policy-enforcing CNI and alerts.
2. Reconcile `falcon-network-policy.yaml` with the actual ingress-controller
   labels and add exact environment-owned CIDR rules for managed PostgreSQL/Redis.
   Never allow their ports to `0.0.0.0/0`.
3. Apply the network policy and verify DNS, ingress and datastore connectivity.
   Stop if policy enforcement or a required edge cannot be proven.
4. Apply `falcon-storage.yaml`; wait until the claim is bound.
5. Create a uniquely named migration Job from `falcon-migrate.yaml`.
6. Wait for migration success. Do not start new workloads after a failed migration.
7. Apply `falcon-api.yaml`, `falcon-runtime.yaml`, and `falcon-frontend.yaml`.
8. Wait for frontend/API rollout and both runtime Deployments to become available.
9. Configure the TLS ingress to route the public origin to `falcon-frontend`;
   preserve CSP and browser headers and add HSTS only at this HTTPS boundary.
10. Do not route public traffic until every smoke check below passes.

The migration is a release job, never an API-replica startup action. Do not use
ORM `create_all` as a production migration substitute.

## Acceptance smoke checks

Record timestamps and the deployed image digest, but no tokens or response
payloads containing user data.

1. `GET /healthz` through the frontend service returns 200, and a deep client
   route returns the SPA without losing Content-Security-Policy.
2. `GET /api/system/health` through the public frontend origin returns 200.
3. `GET /api/system/ready` returns 200 with database `ok`, schema `current`, Redis
   `ok`, and the expected migration revision.
4. Verify the exact worker and scheduler pods:

   ```text
   python -m scripts.check_runtime_health --role worker --local-container
   python -m scripts.check_runtime_health --role scheduler --local-container
   ```

5. Verify CSP, frame denial, content-type denial, referrer policy and permissions
   policy at the public HTTPS origin; verify HSTS at the TLS ingress.
6. Sign in with an approved test account and verify MFA/session policy.
7. Create a project and conversation; send a stable non-provider question.
8. Submit a controlled, non-consequential Work Run. Verify persisted progress,
   terminal status, valid Proof and artifact download.
9. Replace one API pod and download the same artifact again.
10. Exercise one configured provider per enabled live module and verify source,
   timestamp, freshness/unavailable behavior and redacted errors.
11. Verify rate-limit 429 behavior and that a Redis outage makes production
   request protection fail closed.
12. Inspect logs/metrics/traces for request IDs, errors, queue depth and secret leakage.
13. From each Falcon workload, verify allowed destinations succeed and forbidden
    pod, private-network, metadata and unapproved-port probes fail. Record the CNI
    and effective-policy evidence without logging credentials or private payloads.

## Rollback

Application rollback is safe only when the prior image is compatible with the
current schema. Prefer a forward fix after a successful, irreversible migration.

1. Stop new releases and record the incident/change identifier.
2. Drain or pause externally consequential Work admissions; do not blindly
   replay jobs with unknown outcomes.
3. If schema-compatible, roll API, worker and scheduler to the prior approved
   immutable digest together.
4. Re-run readiness, heartbeat and controlled Work smoke checks.
5. If database restoration is required, create a new empty database and use the
   guarded restore command with `--confirm-database`. Never restore over the
   source database. Restore the matching artifact snapshot before validation.
6. Switch traffic only after restored account, project, Run, Proof and artifact
   integrity checks pass. Preserve the failed environment for investigation.

## Incident response

- **Provider outage:** disable or mark the capability unavailable; preserve
  timestamps and never substitute fabricated results.
- **Worker stale:** stop new consequential admissions, inspect lease/heartbeat
  state, reconcile `outcome_unknown` actions, then replace the pod.
- **Redis unavailable:** production requests should fail closed with 503; restore
  Redis before traffic admission rather than enabling process-local fallback.
- **Suspected secret exposure:** restrict access, preserve audit evidence, revoke
  through the provider, rotate under dual control, and restart every consumer.
- **Artifact integrity failure:** deny download, preserve hashes/versions, isolate
  affected storage and reconcile database-to-object ownership.
- **Database corruption:** quiesce writes, preserve the source, restore into a new
  target and validate before any cutover.

## Evidence and release decision

Attach CI run URLs, image digest, migration receipt, readiness output, heartbeat
status, backup manifests, restore rehearsal, smoke-run ID, artifact integrity
receipt, monitoring screenshots and approver identity to the release record.
Update the launch checklist in `LAUNCH.md` at the repository root; only close a gate with observed
evidence from the target environment. A manifest, plan or local test is not a
production pass.

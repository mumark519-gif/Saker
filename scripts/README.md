# Falcon AI scripts

Run these modules from the repository root with its declared Python dependencies installed. Supply configuration through the environment or protected operator configuration; never put credentials in command arguments or commit a production `.env`.

## Isolated coding test dependencies

The `local_test` Code backend is restricted to the testing environment. Its trusted pytest launcher uses the current interpreter with `-I`, which ignores user-site packages and repository/PYTHONPATH imports until trusted pytest has loaded. A successful `python -m pytest` in the parent environment alone does not establish launcher readiness. Check `python -I -c "import pytest; print(pytest.__version__)"` with the exact interpreter used to launch the backend tests. Install declared dependencies into a writable virtual environment and run tests with that environment's interpreter if the base interpreter only has user-site packages. Do not remove isolated mode or add untrusted project paths to load pytest. Production still requires the configured Docker sandbox and an available daemon; local test success does not establish production sandbox readiness.

## Interrupted test evidence

The optional `requirements-training.txt` manifest records the installed Torch/Transformers/Datasets/Accelerate versions used by the notebook experiment regression. Install it alongside `requirements.txt` for that test/training environment; it is not a model checkpoint or proof of trained capabilities. The synthetic notebook regression sets offline flags and does not load pretrained weights. CI's backend test environment installs both manifests; production image dependencies remain separate.

The optional `scripts.pytest_progress` plugin supplements canonical pytest/JUnit reporting with a flushed JSONL lifecycle journal:

```powershell
python -m pytest -q -p scripts.pytest_progress --falcon-progress .test-tmp/backend-new-run.jsonl --junitxml=.test-tmp/backend-new-run.xml
```

Use the exact provisioned test interpreter. The output directory must already exist and the journal filename must be new; existing evidence is never overwritten. Records omit captured output, exception details and raw parameter values. The journal retains events after abrupt Python process termination, not guaranteed power loss. `test_phase` records are not whole-test or whole-suite success: setup, call and teardown can have different outcomes. Only a terminal `run_finished` record establishes a recorded pytest exit code; missing finish means incomplete evidence, even if all preceding records passed. Keep JUnit and terminal output, inspect failures/skips and match verification scope independently. A journal is neither a resumable runner nor proof that a missing process is still alive.

## Durable runtime

- `python -m scripts.worker` runs canonical durable Work dispatch independently of the API/browser. `--once` runs one dispatch cycle and exits nonzero on cycle errors. It can execute admitted jobs: this is not a read-only health check.
- `python -m scripts.scheduler` runs persisted schedules, Mission triggers, Finance monitoring and news refresh. It is a long-running service, not a process-local user timer. Starting it can admit Work and perform configured provider reads.
- `python -m scripts.check_runtime_health --role worker` checks persisted worker heartbeat freshness. Use `--role scheduler` for scheduling, or omit the role to check both. `--instance-id` checks an exact instance; `--local-container` requires configured container identity and cannot be combined with an explicit ID. Exit codes are 0 (fresh), 1 (not fresh), 2 (probe/configuration failure).

Fresh heartbeats do not prove job progress, successful execution, provider health or completion. Inspect persisted Runs, verification and evidence separately. Production API, worker and scheduler must share durable database/object-storage configuration and enforced permissions. The canonical container definitions are in `infra/docker/`; migrations run with `alembic upgrade head` before runtime services.

Connector approval binding (`0044_connector_binding`) requires coordinated deployment: stop older API/executor processes, run migrations, then start the new revision. Older code does not enforce the connection snapshot, so mixed-version executors are not a safe rollout. Historical unbound GitHub actions are preserved but cannot execute under the new code; create and review a fresh action. Reconnection or credential/configuration replacement also requires fresh actions. The migration refuses downgrade while connector actions are pending or running; resolve those actions before rollback. Never backfill bindings from current credentials, which would silently authorize a different connection. A runtime connection check does not make external provider execution atomic with concurrent revocation.

`POST /api/v1/connectors/github/verify` lets an authenticated paid owner recheck the existing encrypted configuration without returning or resubmitting the saved token. It performs a GitHub identity read, not an OAuth exchange or arbitrary action. Failed checks mark unchanged configuration degraded with sanitized errors; concurrent disconnect/replacement wins over the in-flight check. Successful rechecks create a new connection snapshot, so outstanding actions need to be created/reviewed again. Catalog-only adapters remain unavailable for live execution, and a last identity check is not continuous provider-health monitoring.

Recurring schedules currently use legacy UTC rules: Monday=0 through Sunday=6, and day-of-month and weekday must both match. They are not standard cron or recurring local-timezone schedules. Do not globally reinterpret saved schedules; semantics/version migration is still required.

## Recovery

`python -m scripts.postgres_recovery backup <new-archive.dump>` uses `DATABASE_URL` from the environment and requires compatible `pg_dump` and `pg_restore` executables. It validates a nonempty custom-format archive and records a hash manifest. `verify <archive.dump>` checks that manifest and asks `pg_restore` to list the archive; it does not restore or prove application-level recovery.

Restore with `python -m scripts.postgres_recovery restore <archive.dump> --confirm-database <new-database-name>` only after setting the target environment deliberately. The confirmation must match the target database, which must differ from the source recorded in the manifest. There is no `--clean` or automatic database creation; use a separately provisioned recovery database. Test restored schema, data, permissions and Work state before any production cutover. Keep backups encrypted/access-controlled outside the application host, with retention and restore drills.

PostgreSQL client binaries are not Python dependencies, and the current application Dockerfile does not install them. Provision a matching operator/recovery environment; fixture tests with mocked commands are not live backup/restore acceptance.

`scripts.local_storage_recovery` handles local data-volume backup/restore separately from database recovery. Review its CLI and explicit destination guards before restoring; database backup alone does not preserve files/artifacts stored outside the database.

## Source release and training

`python -m scripts.package_release <new-output.zip>` builds the canonical source-only archive with an allowlist, credential-pattern checks and a SHA-256 manifest. Existing output is not overwritten. Secrets, installed dependencies, runtime data, known audit/UI snapshot directories and model weights are excluded. A passing archive guard is not a historical secret audit, cleanup certificate or production deployment test. Use protected/ignored output outside committed source and verify the archive manifest before distribution.

`python -m scripts.falcon_train train --data <dataset.jsonl> --output <model.json>` creates the deterministic character-ngram baseline, not Falcon foundation-model weights. Exported holdout metrics are character-prediction evidence only. Neural training, safety/tool/execution evaluations, serving provenance, versioning and rollback require separate verified implementation and operator resources.

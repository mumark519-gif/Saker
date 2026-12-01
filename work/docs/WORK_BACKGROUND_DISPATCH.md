# Work HTTP dispatch and durable worker

Work start and resume endpoints do not execute long Runs inside development or production HTTP requests. They persist a queue receipt and return the existing Run representation. General Runs are queued as `pending`; new coding Runs retain `created`, while restored coding Runs use `pending` and retain their persisted phase. Neither state means work has completed.

Run the existing worker alongside the API, using the same database, storage configuration and existing provider credentials:

```powershell
.\.venv\Scripts\python.exe -m scripts.worker
```

The existing Docker Compose `falcon-worker` service already supplies this process. A development API without a worker leaves Runs queued; it does not silently fall back to executing tools in the request. The UI polls persisted state and shows the queue receipt in Trail.

Run details show a redacted execution-service heartbeat summary. Missing, stale, errored and unknown status are distinct from a reporting service waiting to claim work. A Run's active database lease is displayed separately; neither a heartbeat nor lease alone proves action progress or completion. A healthy reporting replica can keep the service available when a different replica errors. No worker IDs, infrastructure addresses or exception details are exposed to ordinary users.

## Container health probes

Compose runs the canonical probe inside each worker/scheduler container:

```text
python -m scripts.check_runtime_health --role worker --local-container
python -m scripts.check_runtime_health --role scheduler --local-container
```

Both services explicitly set `FALCON_RUNTIME_CONTAINER_IDENTITY=true`. The runtime and probe derive the same instance ID from the container hostname; the hostname itself is not printed. Run exactly one primary runtime process per service container and keep hostnames unique across replicas. Do not assign the same fixed hostname to scaled containers. Local processes retain random instance IDs unless this container-only setting is explicitly enabled.

The probe checks that exact instance and role, not whichever replica last reported healthy. Missing, stale, error and future-dated heartbeats fail closed. An unconfigured `--local-container`, or combining it with `--instance-id`, exits 2 before opening the database. Database failures print only their exception type. A fresh heartbeat exits 0; an unhealthy persisted state exits 1.

The probe measures persisted runtime liveness, not successful job execution. Completion still requires the existing independent verification and evidence gates. Docker marking a container unhealthy does not itself restart it; configure the deployment's health-based replacement policy separately. Container startup, replacement and device-offline acceptance must be verified against a running Docker/cloud environment, not inferred from local probe tests.

Use `python -m scripts.worker --once` for a controlled single-cycle check. It consumes at most one eligible item per dispatch kind and exits nonzero if any dispatch fails. Each dispatch owns a separate database session, so a general Work error does not suppress coding or task pickup. Errors record only exception types, never raw exception messages. Module launch resolves the canonical application from the repository root without requiring an ambient `PYTHONPATH`.

Only `APP_ENV=testing` together with `FALCON_INLINE_TASK_EXECUTION=true` enables endpoint/background execution for trusted regression tests. The shared `inline_requests_allowed` policy covers Work, task creation/approval, custom-agent runs, Finance creation/retry, and Chat Finance handoffs. Enabling that flag in development or production cannot bypass independent-worker dispatch. Legacy AgentTask execution/persistence still requires convergence into canonical Work; sharing this request boundary does not claim that migration is complete.

Dispatch and recovery use the shared database runner lease. A request cannot supersede a live worker. Recovery retains completed steps, bounded retry budgets and fresh approval requirements. Coding recovery retains its phase and final independent test verifier. No in-memory thread is launched by the request to perform the Run.

Local contract coverage is in `tests/test_work_request_dispatch.py` and `tests/test_request_execution_boundary.py`. Production PostgreSQL concurrency, deployed worker operation and authenticated external side-effect reconciliation require separate acceptance. No credentials are printed, replaced or rotated by this change.

# Falcon Work V1 repository audit

Audited 2026-09-23 against the Verified Execution Kernel V1 objective. This document describes current behavior, not intended behavior.

## Reusable architecture

| Concern | Existing implementation | V1 assessment |
| --- | --- | --- |
| Authentication and ownership | `app/auth.py`, `app/models.py`, `app/api/work.py`, `app/services/code_workspace.py` | Work jobs and managed source are scoped by username and project. Reuse. |
| Persistent jobs and checkpoints | `WorkJob`, `WorkStep`, `WorkObservation`, `WorkCheckpoint`, `WorkJobEvent`, `WorkApproval` in `app/models.py`; `app/services/work_core.py`; migration `0014_work_core.py` | Durable state and event stream exist. Extend the existing records. |
| Code editing and import | `app/services/code_workspace.py` and `/code/projects/*` | Versioned, project owned UTF-8 source, ZIP/GitHub archive import proposals, and atomic edit proposals exist. Reuse for V1 changes and diffs. Imported source is a database workspace snapshot, not a live host Git checkout. |
| Command execution | `app/services/code_execution.py` | Allowlisted commands, bounded output and time, no shell, stripped environment, disposable materialization. Reuse only with an explicit permission and budget gate. |
| Model routing | `app/intelligence/model_router.py` | Reuse the configured coding route for diagnosis and proposals. A model response alone is never a completion signal. |
| Approvals | `app/services/work_core.py` | Exact scope hashes and owner approval exist. Keep for write decisions where policy requires them. |
| Events and UI | `/work/jobs/{id}/events`, `frontend/src/components/WorkView.tsx` | Durable timeline exists. Add criterion and Proof of Work views rather than redesign. |
| Application tests | `tests/test_work_core.py`, `tests/test_code_workspace.py`, `tests/test_project_deletion.py` | Work core currently passes (18 tests on 2026-09-23). These tests do not yet cover the three V1 acceptance scenarios. |

## V1 changes now present in the worktree

- `work_kernel_v1.py` uses the existing Work job, event, checkpoint and managed Code workspace tables for a single coding flow. Migration `0018_work_kernel_v1.py` adds persistent policy, budget, criterion, proof and idempotent action records.
- The worker records a baseline test, model proposal, applied source edit, worker test and separate final test. It stops after two repair cycles and persists a Proof of Work on completion or failure.
- Owner-scoped create, run, pause, resume, cancel, event and proof routes are exposed through the existing Work API. Targeted tests use actual subprocess pytest runs for success, interrupted resume and unresolved failure.
- `code_execution.py` now defaults to a networkless, unprivileged Docker invocation with only the materialized workspace mounted read-only. The local runner is allowed only under `APP_ENV=testing` and is **not** an isolation demonstration. On 2026-09-24, the real Docker runtime security check and all three A/B/C acceptance scenarios passed together against the locally built `falcon-code-sandbox:py311` image. This verifies the local container path, not production isolation or multi-host recovery.

## Still missing or unproven for V1

- V1 now reserves a configured upper-bound cost before each external model call and disables fallback for that call; unpriced providers fail closed. Local Falcon backends reserve zero provider bill. The router still does not expose actual provider usage, so external proof reports a reserved ceiling, not a measured invoice. Operator-supplied rates must be certified upper bounds, and actual billing reconciliation remains missing.
- Runtime is checked before each action, and invocation timeouts are computed immediately before starting the model or test command. A command is rejected rather than rounded up to one second when less than one second remains. The test runner also receives the Job's absolute deadline and refuses to launch if workspace preparation consumes it. Non-test Work V1 model calls now run in a disposable child process that Falcon kills at its wall-clock timeout; tests confirm a deliberately sleeping child is stopped. The child receives only the selected provider's environment variables, with `.env` autoload disabled. A completion crossing the runtime deadline becomes failure. Process-launch/cleanup overhead and any descendant process that escapes the model child can still exceed the deadline; actual external provider billing remains unmeasured.
- Docker execution requires a running daemon and a locally built sandbox image. Both were available for the 2026-09-24 local acceptance run; the test-only runner must never be enabled in a deployed service.
- A separate-process hard-death test now kills a coding runtime after a committed edit and reloads the Job in a new DB session. It waits for the crashed runner's lease to expire before resuming. This passed with the Docker-backed test runner on 2026-09-24. A deployed multi-node recovery scenario remains untested.
- The current V1 coding source is Falcon's DB-managed project workspace. The success acceptance test imports a broken repository ZIP through the real API and passes with Docker-backed pytest. Live host Git checkout/mount support remains outside the verified V1 path.
- Initial Job starts use an atomic database claim. Replayed incomplete actions consume the retry budget, and interrupted proposal/apply commits reconcile from durable Code records. A process-local guard and a renewable database lease now reject simultaneous runners. Each claim receives a new token/generation; stale runners are fenced before state transitions and source writes. SQLite tests cover exclusivity, renewal, expiry and stale-token rejection; a real multi-host PostgreSQL deployment remains untested.
- The minimal frontend now exposes coding V1 progress, tests, budgets, repairs, activity, and proof from backend state; browser-level interaction tests are still missing.
- Owner-scoped outcome metrics are now derived from persisted Jobs and evidence. Actual external provider billing reconciliation and deployed multi-node restart remain unproven.

## Duplicate or conflicting systems

- `app/agents/*` contains several planner, worker, task state and verifier variants. The V1 path should use `work_core.py`, not create another agent runtime.
- `app/worker/task_state.py` is an in-memory task representation. It is not a substitute for durable Work jobs.
- The broad Work planner currently emits research, browser, connector, artifact and parallel tool steps. Those are outside the V1 coding milestone. Preserve existing routes but keep the V1 coding path explicit.
- The current Work coding plan proposes a patch before running baseline tests. It also treats prior observation rows as independent verification. V1 requires actual fresh test output.

## Security boundary and findings

- `app/services/code_execution.py` materializes an owned workspace, strips most environment variables, disallows a shell and limits the executable and timeout. Its local test backend is **not** an OS container boundary. Docker mode was exercised against a real daemon and locally built image on 2026-09-24, but that does not establish a production-grade hostile-code isolation guarantee.
- `FALCON_CODE_EXECUTION_ENABLED` defaults to false in `app/core/settings.py`, so the execution path is unavailable unless explicitly enabled in a controlled worker.
- `app/services/code_workspace.py` rejects traversal, common credential filenames and several secret patterns. This is useful validation but does not prove arbitrary imported code is safe to execute.
- A root `.env` file is present in this workspace. Its values were not read or logged for this audit. Treat any credentials previously included in shared archives as requiring rotation; keep `.env` out of distributable archives.
- Production CORS requires explicit origins in `app/main.py`; development allows `*` without credentials.
- A Docker argument construction test checks that the command is networkless and mounts only the workspace. A real-container test also verified non-root execution, absence of selected provider/cloud credentials, read-only source and root filesystem, and blocked outbound network access. Hostile-code escape testing and production deployment hardening remain unproven.
- The V1 pytest entry point is now a trusted launcher outside the imported source: it imports the installed pytest package under isolated Python startup before adding repository code to the import path. A regression test proves a repository `pytest.py` that prints a fake pass count cannot spoof verification. The coding worker is also forbidden from changing test files or pytest configuration, and the verifier compares their baseline hashes before subsequent runs.
- Every non-baseline test run now checks the persisted Code workspace revision expected from the Job's own last edit. A test proves that an out-of-band Project edit before final verification fails the Job instead of being credited to the worker.
- Completion now checks and locks the exact revision that passed the independent final test until the Job, completion event, and Proof of Work commit together. A regression test proves an edit between the final test and completion changes the outcome to failure instead of certifying stale source.

## Files to extend

- `app/models.py` and a new Alembic migration: V1 budget, policy, criterion and action fields/tables.
- `app/services/work_core.py`: coding only state transitions, baseline, budget and permission gates, bounded repair, resume and final proof.
- `app/services/code_execution.py`: runner interface and stronger isolated execution boundary.
- `app/api/work.py`: V1 create/pause/resume/proof endpoints with owner checks.
- `frontend/src/components/WorkView.tsx`: truthful coding job status, test results, repair count, budget and proof.
- `tests/`: real command based success, restart and unrepaired failure coverage.

## Current test baseline

The full backend `tests` suite completed with exit code 0 on 2026-09-24 using a workspace-local pytest `--basetemp` and `-p no:cacheprovider`. A default-sandbox run without that override produced only fixture setup errors because access to the OS pytest temp folder was denied. The frontend's 4 Node tests and production TypeScript/Vite build passed on 2026-09-24; Vite needed an approved unsandboxed run because its config resolution was denied by the filesystem sandbox. Focused Work V1/model-process tests include real local-test-runner subprocess execution, separate-process hard exit and fresh-session recovery, lease renewal/expiry/fencing, a killable model-child timeout, and API ownership checks. On 2026-09-24, `tests/test_work_v1_docker_runtime.py` plus `tests/test_work_v1_docker_acceptance.py` passed together (4 tests), covering the local Docker boundary and acceptance scenarios A, B, and C. A deployed multi-host environment remains untested.

# Generic task admission on canonical Work

New `POST /tasks` requests now create `WorkJob`, `WorkStep`, the initial checkpoint and a `work_run` usage record in one transaction. They never enqueue `AgentTask` or execute inside the HTTP process. Project-less tasks use one deterministic owner-scoped Work Project; supplied Projects must belong to the caller. Existing paid Work and monthly request limits apply before admission.

`app/services/task_work.py` is an admission/read compatibility adapter, not an executor or another task system. Planning, workers, leases, budgets, permissions, observations, verification, artifacts and recovery remain in the existing canonical Work services. Client `input` is bounded source-context evidence, not identity or approval. Specialized internal dispatch fields remain rejected.

Initial task approval uses a persisted, expiring Work decision bound to the first plan step. `/tasks/{id}/approve` grants only that initial decision using the existing conditional decision transaction. It cannot approve subsequent external actions; those require exact review in Work. Direct Work resume/run cannot bypass an outstanding decision. The task list links canonical entries to the existing Run UI for decisions, progress, recovery and proof.

Task list/detail reads combine owner-scoped canonical jobs with retained legacy records. Pagination is database-bounded; detailed Trails return the latest 200 events in chronological order. Canonical completion/output/artifacts require current completion proof; damaged proof yields `needs_attention` and withheld outputs. Owned history and cancellation remain available after downgrade.

The unused generic HTTP background executor was removed. The saved-agent caller of that helper was removed as well: saved-agent admission remains queued for its existing worker, not an HTTP executor. Existing legacy approval/cancellation and IDs are retained. Saved-agent runs and previously queued legacy tasks still use `AgentTask` and require migration. New scheduled task/Automation dispatch now uses canonical Work as described below. This pass does not remove the legacy worker or claim one fully consolidated execution foundation.

## Scheduled admission consolidation, 2026-10-10

`scripts/scheduler.py` no longer imports or calls legacy enqueue. Existing ScheduledTask and Automation records are retained as schedule configuration. Each due occurrence uses `task_work.admit(..., persist=False)` and commits its canonical Run, checkpoint, usage, source/audit link and due-time advancement together. A conditional update locks and compares the due timestamp, enabled state, goal, Project and (for Automation) approval state before planning. A stale competing snapshot or changed configuration cannot admit its old objective. Admission/checkpoint failure rolls back the advance, retaining the due occurrence for a later independently restarted scheduler.

Unapproved Automations retain their existing recurring-approval gate and do not create a Run. Approving a recurrence never authorizes consequential actions inside its Runs: Work still requires each exact action decision. Current paid/project checks remain before admission; canonical workers recheck execution access. Tasks are discoverable through both existing task history and canonical Run/Proof surfaces. No scheduler-side provider execution occurs.

Local checks: 27 scheduling/Automation/access tests passed (`.test-tmp/schedule-work-admission-20261010.xml`); three additional stale-goal/revoked-approval tests passed (`.test-tmp/schedule-work-scope-20261010.xml`); 29 task/Mission/worker regressions passed (`.test-tmp/schedule-work-regression-20261010.xml`). Changed-file Ruff, isolated-cache compilation and whitespace checks passed. Deprecation/cache-write warnings remain. Independent-session scheduled Finance workers produced actual verified analysis; worker entry-point subprocess regression also passed. These are local SQLite/controlled-provider checks, not live feeds, PostgreSQL concurrent-scheduler acceptance, remote cloud continuation or a full backend/E2E pass. UTC cron behavior is retained; full user-timezone scheduling, schedule admission retry backoff/operator UX and configured production scheduler acceptance remain open.

## Local verification, 2026-10-10

- 96 canonical Work/Finance, generic-task, saved-agent and request-boundary tests passed: `.test-tmp/task-work-core-regression-20261010.xml`.
- 53 admission, ownership/input and retained-task regression tests passed: `.test-tmp/task-work-migration-final-20261010.xml`. These overlap the above run, not 149 unique tests.
- New task integration tests exercise independent-session worker execution with controlled Finance data, real workbook/memo downloads, proof tamper withholding, mixed history pagination, cross-user denial, initial approval/no-bypass, checkpoint rollback and subscription revocation. Four final checks passed before correcting one expiry-test import; the separate expiry rerun passed (`.test-tmp/task-work-expiry-20261010.xml`).
- All 252 frontend tests passed; TypeScript/Vite production build passed (111 modules) after approval to bypass a sandbox-only parent-directory read restriction.
- Changed-file Ruff, isolated-cache compilation and whitespace checks passed. Existing deprecation warnings remain.

No live financial feed, rendered task UI E2E, PostgreSQL concurrency, remote worker/cloud acceptance or whole-backend pass is asserted. No credentials, history or source files were deleted in this migration.

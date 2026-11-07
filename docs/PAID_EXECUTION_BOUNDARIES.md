# Paid execution boundaries

## Canonical policy

`app/enterprise/billing/service.py` is the named capability policy. Unknown plans/features deny access. Free retains Chat/read; recognized paid plans allow Work/Code/agents/connectors/research/generation; enterprise controls require Enterprise. Policy allowance is not a claim that every feature has been implemented or guarded.

The effective plan requires an owned membership, a recognized organization plan, and the latest matching active/trialing subscription. Missing, inactive, unknown or inconsistent records resolve to Free without creating records. Default workspace selection uses the first membership by ID, consistently with commercial workspace selection; it never borrows another membership's paid plan. Explicit workspace selection still verifies membership.

Max is present in the existing plan catalog and Stripe price mapping (`STRIPE_MAX_PRICE_ID`). Operators must configure its actual Stripe price; no live checkout/webhook acceptance is claimed. Existing Pro/Business/Enterprise mappings remain.

## Currently enforced

Both legacy and versioned Code workspace HTTP routes check owned project scope before paid mutation access. Proposals, acceptance, archive/GitHub import and command execution are blocked with 403 for Free/inactive subscriptions before their implementation runs. Owned reads and proposal rejection remain accessible after downgrade. Existing permissions, confirmation, sandbox and source validation remain independent requirements.

Execution tests explicitly seed persisted paid subscriptions; the test environment does not disable authorization.

Interactive/public-HTTP Work browser session creation, action creation, consequential approval and retry now check the same persisted Work entitlement before provider calls or new execution state. Owner/resource lookup precedes the check on existing resources. Downgraded owners retain persisted history, screenshot access, rejection and session deletion. In-flight actions already authorized are not abruptly interrupted; this HTTP boundary does not replace durable-worker checkpoint checks.

Canonical general Work admission checks paid Work access before planning or persistence. Coding admission checks both Work and Code before workspace creation. Chat handoff checks before live context providers; durable Research checks before personal-project creation. HTTP run/resume/step approval also check Work access. Owned history and cancellation remain available. Basic synchronous Research is unchanged.

General and coding workers re-read persisted membership/organization/latest subscription at dispatch, resume, and between steps/phases. General completion and coding final-verification publication also recheck. Revocation pauses the Run with `EXECUTION_ENTITLEMENT_REQUIRED` and a durable checkpoint; completed observations, phase, files and artifacts are retained. Runner leases are still checked and released normally. Long-lived SQLAlchemy sessions refresh entitlement records instead of reusing cached active subscriptions. An already-authorized action/batch finishes its observation before the next boundary; this is not instantaneous interruption of external actions. Restoration requires an explicit resume, not automatic replay.

Legacy agent `/run`, `/prepare` and owned saved-agent run admission use the shared `agents` policy before provider calls or task creation. Generic task creation, task approval and legacy schedule creation use `work`. Owned project/resource lookup and invalid approval-state checks precede entitlement denial. Definitions may still be configured/read/deleted on Free; owned task history and cancellation survive downgrade. This HTTP admission enforcement is complemented by the legacy-worker revalidation below; neither is a migration of `AgentTask` to canonical `WorkJob`.

## Remaining enforcement and acceptance

### Legacy execution migration inventory

Canonical general Work has a Finance domain adapter (`docs/FINANCE_WORK_EXECUTION.md`), using the existing calculation/generation engine, worker lease, paid Work policy, metered reads and persisted verification. New Finance API/Chat, generic tasks and scheduled task/Automation admission now use canonical Work. Retained legacy records and saved-agent execution remain migration gates.

Source inspection confirms `scripts/worker.py::run_worker_cycle` still dispatches `task_service.process_next` alongside canonical general/coding Work. As of 2026-10-10, direct execution and worker claiming recheck persisted paid access and owned Project scope; execution and completion recheck again, and Finance progress boundaries recheck. Denied ready tasks become durably failed with an `execution_denied` event before provider invocation; conditional state updates preserve cancellation/terminal races. This safety boundary does not migrate the queue, interrupt already in-flight calls, or independently guard every internal legacy tool action. Do not remove this path before migrating its active callers:

- `app/api/tasks.py`: retained legacy approval/history only; new generic tasks now admit canonical Work (`TASK_WORK_MIGRATION.md`).
- `app/api/agents.py`: saved-agent runs.
- Retained previously queued Finance tasks: new Finance API/Chat admission and retries now use canonical Work, while old history and queued records remain.
- Previously queued scheduled tasks: new Automation/ScheduledTask dispatch now uses atomic canonical Work admission (`TASK_WORK_MIGRATION.md`); existing legacy jobs remain retained.

Migration must preserve existing IDs/history compatibility, human approval, Finance progress/heartbeat/quota retry behavior, cancellation and artifact ownership while moving execution/checkpoints/verification to canonical Work. Merely adding another guarded queue would not satisfy the one-execution-foundation requirement. This inventory is source evidence, not a completed migration or worker security acceptance.

Automation creation, edits other than a stop-only disable, and approval/activation require owned project scope and paid Work access before mutation. Read/delete/disable/revoke-approval remain available after downgrade, including stop controls for old invalid-scope rows. Required patch fields reject explicit nulls and unknown fields are rejected. Schedule validation shares the scheduler's bounded cron parser; validation is read-only and does not claim activation.

Due Automation/ScheduledTask dispatch rechecks paid access and project ownership before canonical Work admission. Unavailable scope/access disables the schedule with a `schedule.admission.blocked` audit record, retaining its due/history fields. Restoration does not automatically reactivate schedules. Conditional schedule claiming and Work/checkpoint/usage admission now commit together; local stale-snapshot and rollback/restart checks pass. Existing queued AgentTask records are not rewritten; PostgreSQL/cloud scheduler acceptance, admission retry backoff and full timezone/operator UX remain open.

The entitlement-pause status, audit event and checkpoint are staged in one transaction. A checkpoint failure must roll back the attempted pause/event; worker fencing and recovery still apply. Local fault-injection verification is recorded in the completion matrix; PostgreSQL/cloud acceptance remains separate.

- Complete Missions/schedules/webhooks admission/recovery and cross-capability acceptance still require verification. Canonical workers are guarded, but this does not establish platform-wide paid enforcement for legacy agent/task execution.
- Saved-agent and retained legacy task execution remain open migration paths. Advanced connector actions, high-volume research/generation and enterprise APIs require explicit application of the shared policy and usage controls.
- Per-capability quotas, reservations, cost/runtime metering and concurrent admission budgets remain open.
- Stripe live signed-webhook lifecycle, event ordering, upgrade/downgrade recovery, failure policy and production acceptance remain open. Local injected provider events are not live-payment proof.
- UI upgrade/recovery messaging and cross-client paid access must be verified end to end.

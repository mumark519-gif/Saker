# Falcon Work V1 / V1.1 — implementation report (2026-11-04)

Evidence-based status for Falcon Work execution reliability and production readiness. Navigation IA was preserved. No second execution engine was introduced.

## 1. Features implemented

### V1 (retained)
- Canonical **lifecycle** vocabulary on Work job serialization without replacing durable internal statuses.
- Hotel booking provider boundary; mock/test adapter; confirmations never reported as live unless `source=live`.
- Booking Work plan: `booking.search` → `booking.confirm` (approval) → verify → synthesize.
- Schema-aware capability selection; catalog-only connectors are not executable.

### V1.1 (this pass)
- **Complete approval → resume → confirm → verify → complete** API loop against the mock booking provider.
- Persisted approval decisions with exact-scope authorization; reject and cancel fence further execution.
- Duplicate approval / resume cannot create a second booking confirmation (Work lease + mock idempotency ledger).
- Provider failures map to recoverable `blocked` / lifecycle `failed` with `PROVIDER_BLOCKED` events.
- `/tasks` and agent-definition runs continue through `task_work.admit` → Work (`execution_engine=work`, shared job id).
- Legacy `AgentTask` rows remain readable with explicit `execution_engine=legacy_agent_task` and `work_job_id=null`.
- `LicensedBookingAdapter` scaffold documents required credentials/agreements; never invents inventory or confirmations.
- Frontend `WorkRunStatus` covers all product lifecycle states used by the Work UI.
- Hosted CI already runs Work V1 + V1.1 acceptance, backend suite, frontend tests/build/typecheck, and dependency audits.

## 2. Files created / changed / removed

**Created (V1 + V1.1)**
- `app/services/work_lifecycle.py`
- `app/services/booking_provider.py` (expanded in V1.1)
- `app/services/booking_work.py`
- `tests/test_work_v1_acceptance.py`
- `tests/test_work_v1_1_acceptance.py`
- `docs/WORK_V1_IMPLEMENTATION_REPORT.md`

**Changed (V1.1)**
- `app/services/booking_provider.py` — mock confirmation ledger + `clear_mock_booking_confirmations`; `LicensedBookingAdapter`; env resolution prefers licensed scaffold over fake live
- `app/services/work_core.py` — `BookingProviderError` → `blocked` + `PROVIDER_BLOCKED`
- `app/api/tasks.py` / `app/api/agents.py` — legacy AgentTask serialize marks non-Work engine explicitly
- `app/services/task_service.py` — `enqueue` documented as legacy/tests-only; product admissions use `task_work`
- `frontend/src/components/WorkRunStatus.tsx` — paused / completed / failed / cancelled / awaiting_* copy
- `.github/workflows/ci.yml` — already includes Work V1.1 acceptance (verified; no structural redesign)

**Removed**
- None

## 3. Database changes and migrations

- No new migration. Reuses `work_jobs`, `work_steps`, `work_approvals`, `work_checkpoints`, `work_job_events`, `work_observations`, artifacts JSON.
- Mock confirmation ledger is **in-process only** (test proof), not a new table.

## 4. API behavior

| Action | Behavior |
|---|---|
| `POST /work/jobs` | Creates durable job; response includes `lifecycle` + `lifecycle_states` |
| `POST /work/jobs/{id}/run` | Runs to `waiting_approval` / `awaiting_approval` for booking.confirm |
| `POST .../steps/{id}/approve` | Exact `scope_hash` (+ confirmation hash when required); persists granted Decision; duplicate → 409 |
| `POST .../steps/{id}/reject` | Persists denied Decision; job → `cancelled`; resume → 409 |
| `POST /work/jobs/{id}/cancel` | Cancels pending/running; expires open Decisions; late approve/resume → 409 |
| `POST /work/jobs/{id}/resume` | Claims runner lease; executes from checkpoint; completed/cancelled → 409 |
| `POST /tasks` / agent definition runs | Canonical Work job; `work_job_id == id`, `execution_engine=work` |
| Booking confirm result | `source=test_adapter`, `live=false`, confirmation ids prefixed `TEST-` under mock |

## 5. Tests executed and exact results

| Suite | Result |
|---|---|
| `pytest tests/test_work_v1_1_acceptance.py` | **10 passed** |
| `pytest tests/test_work_v1_acceptance.py tests/test_work_v1_1_acceptance.py tests/test_capability_selection.py tests/test_chat_auto_work.py tests/test_saved_agent_work_contract.py` | **50 passed** |
| `node --test tests/workRunStatus.test.mjs` | **10 passed** |
| `ruff check` on changed Python modules | **All checks passed** |

### V1.1 acceptance coverage (1–10)

1. Approval then successful resume → completed + verified booking artifact  
2. Rejected approval prevents execution  
3. Cancelled jobs cannot continue  
4. Duplicate approval cannot duplicate booking  
5. Worker restart / expired lease restores and completes  
6. Two concurrent resumes → one confirm, peer 409  
7. AgentTask (`/tasks`) uses canonical Work lifecycle  
8. Provider confirm failure → blocked + `PROVIDER_BLOCKED`  
9. Chat→Work booking admission intact; licensed adapter readiness honest  
10. API exposes lifecycle states consumed by the frontend  

## 6. Multi-worker verification

Verified in-process against shared durable SQLite test DB (same claim/lease code path as production):

- Job claiming via `work_runner.claim` (CAS on token + lease expiry).
- Concurrent resume: second worker receives HTTP 409 while first holds the lease.
- Crash simulation: expire lease while `running`, `process_next_work_run` reclaims and completes.
- Idempotent mock confirmations keyed by authorization Decision id.
- Cancellation sets `cancel_requested` and terminal status so peers cannot continue.

**Infrastructure limitations**
- Acceptance concurrency is threaded against one DB process (SQLite). Production multi-host must use **Postgres** (or equivalent) with the same CAS lease semantics; Redis is not required for claim fencing.
- Lease TTL is short (`LEASE_SECONDS=6`); operators must run ≥1 healthy `scripts/worker.py` replica.
- Mock confirmation ledger is not shared across processes — durable idempotency for live partners must be partner-side + Work step completion state (already fenced).

## 7. Licensed booking adapter readiness (no fake live)

`LicensedBookingAdapter` implements the provider Protocol and readiness surface:

| Capability | Status |
|---|---|
| Authentication | Required — not live without credentials |
| Availability lookup | Required — `search` raises until live client is wired |
| Price verification | Required (contract field) |
| Cancellation terms | Required (contract field on offers) |
| Booking confirmation | Required — `confirm` raises; never invents ids |
| Provider reference | Required |
| Confirmation retrieval | `retrieve_confirmation` raises until wired |
| Error mapping | Via `BookingProviderError` → Work `PROVIDER_BLOCKED` |

**External credentials / agreements required for live execution**
1. `FALCON_BOOKING_API_KEY`
2. `FALCON_BOOKING_LIVE_URL`
3. `FALCON_BOOKING_PARTNER_ID`
4. Signed licensed inventory distribution agreement with the booking partner
5. Production webhook/callback endpoint registered for confirmation retrieval
6. Operator authorization to perform paid reservations against the partner account

Until a real partner HTTP client is merged, `implementation_status` remains `unavailable` and `can_search` / `can_book` are false even if env vars are present. Automated tests continue to use `FALCON_BOOKING_PROVIDER=mock`.

## 8. Hosted CI

`.github/workflows/ci.yml` jobs:

- **Backend**: pip-audit, compileall, ruff (F,I), Work V1 + V1.1 acceptance, full `pytest tests` (excl. e2e), `FALCON_BOOKING_PROVIDER=mock`
- **Frontend**: npm ci, npm audit (high), `tsc --noEmit`, `npm test`, production build artifact
- **Browser e2e** + **container** compose/image builds

## 9. Security findings

- Exact-scope Decision hashes required; stale/duplicate grants fail closed (409).
- Booking confirm requires a granted Decision id; empty authorization fails.
- Test-adapter bookings cannot be marked `live=true`.
- Licensed adapter refuses to invent inventory/confirmations.
- Concurrent workers cannot both execute the consequential confirm step under an active lease.
- Do not commit `.env` or partner secrets.

## 10. Remaining blockers

1. Wire a real licensed partner HTTP client behind `LicensedBookingAdapter` after credentials + agreements exist.
2. Production multi-host HA rehearsal on Postgres (lease expiry + two worker replicas) outside CI SQLite.
3. Legacy `AgentTask` queue (`task_service.process_next`) retained for historical rows/tests; new admissions already use Work — full deletion of the legacy runner is a later cleanup.
4. Unrelated pre-existing frontend failure: `sidebarRename.test.mjs` (“New appears once…”) observed when running the full frontend suite; not introduced by Work V1.1 lifecycle copy.

## 11. Live integration readiness

| Area | Ready? |
|---|---|
| Mock booking approve/resume/complete | **Yes** (acceptance green) |
| AgentTask → Work admission | **Yes** for `/tasks` and agent definition runs |
| Multi-worker lease fencing (code + tests) | **Yes** in CI; Postgres HA drill still outstanding |
| Live booking | **No** — credentials + partner client + agreements required |
| Hosted CI Work acceptance | **Yes** |

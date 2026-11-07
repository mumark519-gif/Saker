# Falcon — final acceptance checklist

Evidence-oriented checklist for commercial readiness. Items marked **PASS** have automated or documented proof in this checkout. **BLOCKED** needs operator credentials or external infrastructure. **PARTIAL** has code but incomplete proof.

## A. Six independent products

| # | Criterion | Status | Evidence |
|---|---|---|---|
| A1 | Logo switcher lists Falcon, Code, Work, Finance, News, Maps | PASS | `frontend/src/lib/products.ts`, `productSwitcher` / `sixProductsArchitecture` tests |
| A2 | No Chat\|Work composer toggle | PASS | `ChatView.tsx`, `exploreQuickLinks.test.mjs` |
| A3 | No product shortcuts in Chat ⋯ | PASS | Conversation/account menu only |
| A4 | Dedicated shells (not six tabs) | PASS | `App.tsx` standalone routing; WorkProductView |
| A5 | Product switch preserves sessions / does not cancel jobs | PASS | Navigation-only; Work leases independent |
| A6 | Deep links (`#/finance?finance_run=`, `#/runs`) | PASS | `surfaceRoute.ts`, Work/Finance APIs |
| A7 | Responsive + loading/empty/error states | PARTIAL | Present per product; full a11y audit outstanding |

## B. Shared Kernel

| # | Criterion | Status | Evidence |
|---|---|---|---|
| B1 | Intent → capability routing | PASS | `classify_task`, `capability_selection`, chat auto-work tests |
| B2 | Catalog-only connectors not executable | PASS | `discover_connected_connectors`, capability selection |
| B3 | Durable Work state + leases | PASS | `work_core`, `work_runner`, V1.1 acceptance |
| B4 | Single admission for `/tasks` | PASS | `task_work.admit` |
| B5 | No dual competing Work engines for new jobs | PASS | Worker still drains legacy AgentTask queue for historical rows |
| B6 | Exact-scope approvals | PASS | `grant_approval`, destructive decision tests |

## C. Connectors

| # | Criterion | Status | Evidence |
|---|---|---|---|
| C1 | GitHub PAT connect/verify/actions | PASS | `connector_service`, connector contract tests |
| C2 | Catalog-only cannot store credentials | PASS | `install` raises PermissionError → HTTP 409 |
| C3 | Slack/Notion/Gmail/Drive/Shopify live OAuth | BLOCKED | Catalog only — need client IDs + partner implementation |
| C4 | Booking live partner | BLOCKED | `LicensedBookingAdapter` scaffold; mock for tests |

## D. Finance / News / Maps

| # | Criterion | Status | Evidence |
|---|---|---|---|
| D1 | Finance adapters (Alpha Vantage / SEC) | PARTIAL | Code + mock tests; live key required |
| D2 | News licensed RSS | PARTIAL | Empty feeds = disconnected UI |
| D3 | Maps Mapbox search/routes | PARTIAL | Real API when token set; no basemap tiles claimed |
| D4 | Honest unavailable states | PASS | Product empty states + `/status` |

## E. Work / Code execution

| # | Criterion | Status | Evidence |
|---|---|---|---|
| E1 | Approve → resume → verify booking (mock) | PASS | `test_work_v1_1_acceptance` |
| E2 | Multi-worker lease fencing | PASS | In-process SQLite acceptance |
| E3 | Postgres multi-host HA drill | BLOCKED | Operator infra |
| E4 | Code workspace + proposals + coding jobs | PARTIAL | Working; Monaco/LSP not connected (honest note) |
| E5 | Worker + scheduler compose health | PASS | `docker-compose.yml` healthchecks |

## F. Security & commercial

| # | Criterion | Status | Evidence |
|---|---|---|---|
| F1 | Auth + JWT sessions | PASS | Auth tests |
| F2 | Tenant isolation tests | PASS | Work/Finance/code isolation tests |
| F3 | Production settings fail-closed | PASS | `validate_production_settings` |
| F4 | Rate limit Redis in production | PARTIAL | Required for `/ready`; needs Redis deployed |
| F5 | Stripe checkout + webhooks | BLOCKED | Needs live Stripe keys |
| F6 | MFA end-to-end in staging | PARTIAL | Code present; staging proof open |

## G. Deployment

| # | Criterion | Status | Evidence |
|---|---|---|---|
| G1 | Docker Compose single-host | PASS | `infra/docker/docker-compose.yml` (+ provider env passthrough) |
| G2 | Hosted CI green on remote | BLOCKED | Workflow exists; not proven on this checkout's host |
| G3 | GCP Cloud Run + Cloud SQL | PARTIAL | Runbook `infra/gcp/DEPLOYMENT_GCP.md` — **not deployed** (no GCP credentials) |
| G4 | Production smoke against public URL | BLOCKED | Requires provisioned environment |

## H. Testing gates (run before claiming release)

```text
pytest tests/test_work_v1_acceptance.py tests/test_work_v1_1_acceptance.py \
  tests/test_connectors_contract.py tests/test_platform_final_acceptance.py \
  tests/test_billing_entitlements.py tests/test_chat_auto_work.py -q
cd frontend && npm test && npx tsc --noEmit && npm run build
docker compose -f infra/docker/docker-compose.yml config
```

Release is **not** approved until G2–G4 and all BLOCKED commercial credentials are resolved or explicitly scoped out of the sold SKU.

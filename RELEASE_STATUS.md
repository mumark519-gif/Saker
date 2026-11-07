# Falcon AI — Release status

**Status: active release candidate work; not approved for production launch.**

Falcon has substantial application functionality, but repository code and
local tests do not prove the external systems required by the canonical product
objective. Canonical gates: `docs/FINAL_ACCEPTANCE_CHECKLIST.md`,
`docs/PLATFORM_DEPENDENCY_MAP.md`, `docs/FINAL_PLATFORM_REPORT.md`,
`infra/gcp/DEPLOYMENT_GCP.md` (runbook only — not a live deploy).
Historical notes remain in `docs/COMPLETION_MATRIX_CURRENT.md` and
`docs/SESSION_HANDOFF_2026-11-02.md`.

## Verification follow-up — 2026-11-02

- Recreated local Python 3.12.10 venv after broken 3.14 install path.
- Mounted account `/preferences` on root and `/v1`; chat injects custom
  instructions into Own Module system context (skipped for incognito).
- Frontend: conversation title, Product Search → command palette, Customize
  Agents/Instructions, Falcon Code brand switcher.
- Evidence this session: backend prefs/chat-instruction/auth focused tests
  **7 passed**; frontend `npm test` **365 passed**; `npm run build` **passed**.
- Local E2E slice **passed** (`docs/E2E_ACCEPTANCE_2026-11-02.md`): auth, prefs,
  honest Maps/News/connectors, live Gemini chat, durable Work completion with
  proof, Code workspace metadata. Milestone ZIP packaged under `releases/`.
- Full-suite, hosted CI, production Postgres/TLS, and live News/Maps/Finance
  provider acceptance remain open.

## Implemented application foundations

- Separate Falcon AI and Falcon Code product shells under one authenticated platform.
- Chat, streaming, projects, persistent files/artifacts, memory and source receipts.
- Automatic capability routing for current research, Finance, News, Maps, Code,
  and durable Work handoffs, with source restrictions and approval boundaries.
- Durable Runs, Missions, worker/scheduler entry points, recovery, Decisions,
  evidence gates, Proof, artifact integrity, and protected downloads.
- Finance workflows, market-data adapters, valuation outputs, portfolios,
  watchlists and alerts with freshness/entitlement labels.
- Configured-feed News ingestion, provenance, search, saved stories, clustering,
  alerts, briefs and Work investigation.
- Provider-backed Maps search, routing, matrices, trips, schedules and layers.
- Authentication, MFA/session controls, tenant boundaries, billing/entitlements,
  audit records, rate limiting, connectors, skills and agent registries.
- Separate unprivileged frontend and backend container images; the frontend
  serves the SPA, proxies same-origin API traffic and applies CSP. Compose and
  Kubernetes include frontend, API, migration, worker, scheduler and shared storage.
- Falcon-scoped Kubernetes default-deny network policy with narrow ingress,
  DNS, datastore and public-provider egress contracts.
- GitHub Actions source now defines backend, frontend, controlled-browser and
  container gates. It has not yet run on a hosted repository in this checkout.

## Locally verified in the latest deployment/security slice

- Python and locked frontend dependency audits: **zero known vulnerabilities**.
- Durable embedding migration: **2 passed**; vector/Knowledge lifecycle: **6 passed**.
- Authentication/account/security/production/CI regression: **45 passed**.
- Frontend: **365 passed**, production build passed with **582 modules**.
- Frontend deployment/Kubernetes/CI/release-document contracts: **17 passed**;
  same-origin `/`, `/code`, and API readiness smoke checks passed.
- Kubernetes policy suite: **8 passed**; seven NetworkPolicy documents parsed
  and their required/denied edges passed source contracts.
- Latest source-only release archive: **878 files**, credential-pattern guarded and
  accompanied by an internal SHA-256 manifest.
- Kubernetes/CI/runtime/readiness selection: **22 passed**, zero failures.
- Kubernetes manifest selection: **4 passed**; Ruff passed.
- Local worker and scheduler database heartbeats: **fresh**.
- Local API liveness/readiness and frontend: **HTTP 200**.

These are scoped results, not a current full-platform regression or production
certificate. Consult the test report for broader historical evidence and its
scope limitations.

## Launch blockers requiring external or broader acceptance

1. Run the new hosted CI workflow and resolve every failure or skip; obtain a
   frozen full-backend, frontend, browser and both image-build results for one commit.
2. Configure licensed model, search, Finance, News and Maps providers and test
   their actual quotas, freshness, outages, OAuth scopes and terms.
3. Provision and verify production PostgreSQL, Redis, shared/object storage,
   secret management, network policy, DNS, TLS, ingress, monitoring and alerts.
4. Rehearse migration, consistent database-plus-artifact backup/restore,
   rollback and incident response on isolated production-like infrastructure.
5. Complete real browser/connector booking and multi-system Work journeys with
   explicit approval, receipts, idempotency and failure recovery.
6. Complete real sandboxed repository repair, independent tests, review and
   authorized Git/PR acceptance for Falcon Code.
7. Exercise live billing/OAuth, device/client continuity, security/load tests,
   accessibility and responsive critical journeys.

No missing credential, live deployment, provider entitlement, purchase,
reservation, or external action is represented as complete by this file.

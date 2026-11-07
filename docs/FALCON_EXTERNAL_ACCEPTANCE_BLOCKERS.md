# Falcon external acceptance ledger

Updated 2026-10-04. Full product status: **NOT COMPLETE**.

This ledger separates controlled local evidence from acceptance requiring external systems. An unverified gate is not proof that its credentials or infrastructure are absent. Existing keys must be reused without exposing, replacing or rotating them. No live system was probed for this update.

The implementation and historical evidence ledger is [the completion matrix](FALCON_FINAL_COMPLETION_MATRIX.md); current test snapshots are in [the test report](FALCON_FINAL_TEST_REPORT.md). Passing local contracts does not close any gate below.

| Gate | Current acceptance status | Evidence required to close |
| --- | --- | --- |
| Production domain and TLS | EXTERNAL ACCEPTANCE BLOCKED — source now includes the frontend image, same-origin proxy and CSP, but no verified live deployment is recorded | Resolve the authorized product domain; build and scan both images, validate certificate, frontend/API routing, CSP/HSTS preservation, account flow and health/readiness against the actual deployed release. Audit existing AWS resources before any replacement. |
| Cluster network isolation | EXTERNAL ACCEPTANCE BLOCKED — Falcon-scoped default-deny policies exist, but no CNI enforcement evidence is available | Reconcile ingress/CoreDNS labels and exact managed PostgreSQL/Redis/provider destinations; prove allowed paths and denied cross-pod, private-network, metadata and unapproved-port probes in the target cluster. |
| Production workers and recovery | EXTERNAL ACCEPTANCE BLOCKED — deployment/recovery acceptance unproven | Show canonical Run pickup, process interruption/recovery, durable queue/database state, operator heartbeat/alerts and no repeated side effects on deployed services. |
| PostgreSQL concurrency and restore | EXTERNAL ACCEPTANCE BLOCKED — local contracts are insufficient | Exercise concurrent Mission admission on PostgreSQL; perform a consistent database/file restore into a separate approved target and verify restored account/Run/Proof data. Never restore over the source database. |
| Real code sandbox | EXTERNAL ACCEPTANCE BLOCKED — historical full regression skipped four Docker-dependent cases | Verify available daemon/image and rerun the actual isolated failing-repository repair journey, independent verifier and egress/path boundaries. |
| Browser/computer and multi-system Work | EXTERNAL ACCEPTANCE BLOCKED — controlled authenticated external journey unproven | Use approved test accounts/resources; review exact material action; verify read/write, recovery and externally observable result with canonical Proof. Do not equate an attempted action with success. |
| Connections | EXTERNAL ACCEPTANCE BLOCKED — provider-by-provider live acceptance unproven | For each supported provider, verify OAuth, refresh, read, scoped approved write, replay safety, revoke and audit on approved resources. A catalog record alone cannot pass. |
| Finance | EXTERNAL ACCEPTANCE BLOCKED — limited existing-key live evidence does not establish the full journey | Using the existing configured provider key, obtain sourced/as-of market and statements data, build an auditable valuation and editable model/memo, and verify stale/unavailable behavior. Preserve missing-data warnings rather than manufacturing current prices. |
| News | EXTERNAL ACCEPTANCE BLOCKED — licensed fresh-feed acceptance unproven | Verify current sourced ingestion, cluster/timeline, citations, save/alert and canonical Work handoff. Treat semantic clustering and other unfinished code separately from provider access. |
| Maps | EXTERNAL ACCEPTANCE BLOCKED — licensed live provider journey unproven | Verify authorized provider configuration and attribution, then search/details/routes/optimization/opening-hour constraints, user layer, persisted Trip and Work handoff. Do not infer that a token is absent without checking presence safely. |
| Billing | EXTERNAL ACCEPTANCE BLOCKED — real provider lifecycle unproven | In an authorized billing test environment verify checkout, webhook replay, entitlements, usage, portal, upgrade/downgrade/cancel and failed payment. No real customer charges as an acceptance shortcut. |
| Cross-device clients | EXTERNAL ACCEPTANCE BLOCKED — actual target-device journeys unproven | Verify the same persisted account/Hub/Run on supported desktop/mobile/extension clients, Decisions and cloud continuation; validate signed packaging and notification delivery where required. |
| Operations and release | EXTERNAL ACCEPTANCE BLOCKED — live rollback/alerts/security/load acceptance unproven | Record deployed release identity, load/security results, alert destination and delivery, backup/restore evidence and an approved rollback drill. |

## Recording an acceptance result

Record the exact release/configuration (no secrets), approved resources, timestamp, commands or journey, observed result and durable evidence location. Distinguish success, failure, unavailable configuration and incomplete implementation. Only verified evidence closes a gate; a plan, mock, source file, old process handle or local green test cannot do so.

## Next safe work

Continue M2/M3 runtime and rendered Work acceptance before advancing milestone exits. Background Work activity refresh is implemented and locally tested; rendered isolated same-browser two-tab Mission discovery and unsaved draft preservation passed (`.test-tmp/work-background-discovery-20261004.png`). Scheduled Run execution/discovery, actual separate-device continuity, offline recovery and production polling behavior remain unverified. This ledger does not supersede the full objective or claim all non-external implementation is complete.

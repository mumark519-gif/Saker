# Falcon release checklist

Status: **NOT COMPLETE**. This checklist preserves the full canonical objective; it is not a release approval or evidence that implementation is finished.

## Current evidence

Consult `FALCON_FINAL_TEST_REPORT.md` and `FALCON_FINAL_COMPLETION_MATRIX.md` for exact commands, terminal results and historical failures. The full backend regression started on 2026-10-05 is still running in session `11133`, with JUnit target `.test-tmp/full-backend-20261005-notifications.xml`. Never stamp a release from a partial run. Existing credentials are preserved; this checklist does not authorize rotation or deployment.

## Mandatory gates

Each unchecked gate requires current implementation inspection plus authoritative acceptance evidence. A route, mock, documentation file or passing narrow test does not close an entire gate.

- [ ] M0: canonical source inventory, current full backend/frontend regression, secret scan and resolved baseline failures. Record every skipped acceptance test and its exact blocker.
- [ ] M1: all six focused shells, shared account/Hub context, responsive navigation and guarded route changes rendered and tested; no disconnected placeholders.
- [ ] M2: canonical Mission/Run runtime verifies repair, hard interruption/resume, bounded unresolved failure, denial, budget exhaustion and duplicate-side-effect prevention. Include real sandbox and database-concurrency evidence, not only local doubles.
- [ ] M3: Command Center, Missions, Runs, Hubs, Deliverables, Vault, Routines, Decisions, Proof, Crew, Playbooks, Connections and Live View expose real persisted state; loading/error/empty/offline and recovery journeys pass.
- [ ] M4: controlled real multi-system browser/computer/Connection Run produces receipts and Proof; failure recovery, authentication, approval, revocation and idempotency pass.
- [ ] M5: multi-source research produces editable document, spreadsheet, presentation and PDF Deliverables with citations, versions, exports and visual verification.
- [ ] M6: Chat streaming/cancel/retry, attachments/citations/history/Hub persistence, voice and Work/Code handoffs pass rendered acceptance.
- [ ] M7: controlled real repository failing-test repair passes fresh independent verification, exact diff review and authorized Git/PR flow in the supported sandbox. Deployment is separately authorized and verified if requested.
- [ ] M8: Finance provider timestamps/units/staleness, valuation/model/risk/report/spreadsheet and Work handoff pass with a real configured provider; unavailable credentials are explicit external blockers.
- [ ] M9: fresh sourced News ingest, clustering, timeline, saved stories/alerts and Work investigation pass with provenance.
- [ ] M10: Maps natural-language search, sourced details, route/matrix optimization, hours/schedule constraints, Trip persistence, user layers, reasoning and Work handoff pass the specified ten-step journey.
- [ ] M11: supported web/desktop/mobile/extension continuity, Decisions, notifications and cloud/local continuation pass on target clients without a second task engine.
- [ ] M12: billing lifecycle/replays/entitlements/usage, org/RBAC/admin/SSO path, developer API/CLI, security/load tests and real production readiness pass.
- [ ] M13: only after earlier exits, source freeze/tag, proven obsolete-code cleanup with rollback, full regression/visual/security checks and real production smoke tests complete.

## Production evidence required before launch

- [ ] Verified public domain, DNS, HTTPS/TLS and frontend-to-backend routing.
- [ ] Production database migrations rehearsed on a backup/restore clone; populated or unfamiliar schemas preserved and reconciled, not dropped to make migrations pass.
- [ ] API, queue and worker health, restart recovery, storage permissions and provider policies verified in the actual deployment.
- [ ] Logs, metrics, traces, security audit and actionable alerts inspected without leaking credentials or private reasoning.
- [ ] Backup restore, release rollback, incident/support workflow and operator access tested.
- [ ] Docker/sandbox, OAuth/provider, billing, signing and licensing blockers resolved or explicitly accepted by the authorized launch owner. Acceptance of an external dependency does not waive insecure or disconnected software.

## Required evidence artifacts

- [ ] `FALCON_FINAL_COMPLETION_AUDIT_2026-09-27.md`: current path-by-path truth audit.
- [ ] `FALCON_FINAL_COMPLETION_MATRIX.md`: requirement-by-requirement evidence and exact remaining blockers.
- [ ] `FALCON_PRODUCT_ARCHITECTURE.md`: one platform and one verified runtime.
- [ ] `FALCON_UI_ARCHITECTURE.md`: focused surfaces, shared primitives, states and accessibility.
- [ ] `FALCON_PRODUCTION_RUNBOOK.md`: verified deployment, health, restore, rollback and incident procedures.
- [ ] `FALCON_SECURITY_REVIEW.md`: findings, remediation and current security acceptance evidence.
- [ ] `FALCON_EXTERNAL_ACCEPTANCE_BLOCKERS.md`: exact externally blocked checks, no fake passes.
- [ ] `FALCON_FINAL_TEST_REPORT.md`: current commands/results and preserved failure/skip diagnostics.
- [ ] This checklist audited against the actual current state before release.

Do not check a box based on intention. The final release decision requires all critical paths in the objective to work end-to-end and withstand requirement-by-requirement scrutiny.

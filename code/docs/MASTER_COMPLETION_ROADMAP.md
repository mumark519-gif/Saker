# Kernel AI — Master Completion Roadmap

**Read-only audit result:** Source exists, but Kernel AI is not production-ready or fully launch-verified.

## Priority 0 — Critical

1. **Production data path**
   - Run migrations 0001–0005 against real PostgreSQL.
   - Make SQLite fallback impossible in production.
   - Add migration, seed, backup, and restore verification.

2. **Secret and auth hardening**
   - Require a strong unique APP_SECRET_KEY in production.
   - Add dedicated KMS/Vault secret-key configuration.
   - Add session revocation/listing and email token delivery UI.
   - Add password-reset and verification result pages.

3. **Real provider correctness**
   - Replace speculative model IDs with live API-verified IDs.
   - Add live-provider smoke tests.
   - Add timeout, retry, circuit-breaker, and usage/debit error semantics.
   - Implement heartbeat while provider/model calls are running.

4. **Worker reliability**
   - Verify a real worker against Postgres with lease/heartbeat recovery.
   - Ensure provider call and Docker operations cannot lose lease ownership silently.
   - Add task retry/dead-letter and stale lease observability.

5. **Sandbox**
   - Build/publish the sandbox image.
   - Start Docker/Postgres/Redis.
   - Test one-shot and fleet execution, cancellation, timeout, filesystem isolation, and network policy.

6. **Authorization consistency**
   - Apply organization membership/RBAC consistently to projects and repositories.
   - Prevent cross-tenant access in MCP, marketplace, agent, file, Git, debug, and PTY routes.

## Priority 1 — Launch

1. Complete Stripe lifecycle: subscription, cancellation, downgrade, failed payment, refund, invoice, and customer mapping.
2. Complete GitHub live OAuth/import/branches/commit/PR flows.
3. Complete desktop Rust build and Windows x64 installer.
4. Add checksum and signature verification for desktop releases.
5. Complete SMTP verification/reset/security templates and delivery failure logging.
6. Complete Node DAP and live variable/stack/step controls.
7. Complete live LSP round-trips for completion, hover, definition, references, rename, formatting, and outline.
8. Add Playwright E2E against running API/web/worker and desktop smoke automation.
9. Add hosted status/monitoring/alerts.
10. Add backup/restore and incident runbooks.

## Priority 2 — Enterprise

1. Implement real SAML/OIDC SSO.
2. Implement SCIM provisioning and deprovisioning.
3. Implement organization spend pools and enforced limits.
4. Add team project policies and audit event completeness.
5. Add signed marketplace package format and signature verification.
6. Add Open VSX catalog/distribution or explicitly exclude it from enterprise claims.
7. Add enterprise legal/invoice/billing controls.

## Priority 3 — Improvements

1. Dedicated agent memory and context compression.
2. Browser automation tools.
3. Redis caching/rate limits/job coordination.
4. macOS/Linux installer quality and updater channels.
5. Performance optimization and bundle splitting.
6. Additional IDE language servers and debugger adapters.
7. Marketplace third-party review/sandboxing.

## Dependency-aware sequence

1. Database/migration/security hardening.
2. Auth verification/reset UI plus SMTP.
3. Provider registry/live smoke harness.
4. Worker/lease/provider heartbeat.
5. Docker sandbox and fleet.
6. GitHub live integration.
7. Billing lifecycle.
8. Desktop build and signing.
9. LSP/DAP and marketplace hardening.
10. SSO/SCIM/enterprise controls.
11. Hosted deployment/observability/backups.
12. Playwright and release acceptance.

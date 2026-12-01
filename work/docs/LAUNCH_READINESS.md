# Falcon Launch Readiness

This file is intentionally a live gate, not a claim that Falcon is finished.
The master specification remains the definition of 100% completion.

## Verified in this source archive

- Backend unit/integration suite passes in the supplied environment.
- Public `/api/*` compatibility boundary is implemented.
- Security response headers and request IDs are emitted.
- Alembic has a migration for document storage and chat attachments.
- Frontend source is packaged without platform-specific `node_modules`.
- Docker healthcheck targets the same public API boundary used by the frontend.
- Commercial plan definitions are centralized in `app.enterprise.commercial`.

## Still launch blockers requiring real environments or additional implementation

- Production frontend build on the deployment platform and browser E2E.
- Real provider credentials, model failover and multimodal provider verification.
- Production object storage (S3) rather than local document storage for multi-instance deployment.
- Distributed rate limiting/abuse controls.
- Email verification, password reset, MFA, session/device management and SSO.
- Real payment processor checkout, billing portal, invoices and idempotent webhooks.
- Persistent background-agent task store/queue and scheduled jobs.
- Full project/workspace context model.
- Public API versioning, SDKs and Falcon CLI.
- Native iOS/Android and Windows/macOS/Linux clients.
- Admin/support/incident workflows.
- Full security, load, recovery and cross-platform testing.
- Production DNS/TLS/AWS smoke tests.

Do not change these blockers to “complete” merely because files or stubs exist.

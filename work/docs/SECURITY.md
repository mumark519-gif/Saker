# Falcon security review

**Status:** open findings remain; not a production security approval.  
**Review date:** 2026-10-28

## Scope and evidence boundary

This review covers the current application source, deployment templates and
local automated contracts. It does not cover a live cloud account, network,
secret manager, provider tenant, signed client, production data set or external
penetration test. The dated test report is the authority for executed results.

Latest focused evidence: 53 migration, vector, Knowledge, authentication,
account-security, production-boundary and CI tests passed; Ruff passed all
changed Python files. Local Python and locked frontend dependency audits found
no known vulnerabilities. This is scoped evidence, not a full current regression.

## Implemented controls

| Area | Current control | Evidence boundary |
| --- | --- | --- |
| Authentication | Hashed passwords, access-token expiry, email verification policy, TOTP MFA, recovery codes and session/security endpoints | Local auth/account tests; live SMTP/OAuth and adversarial session testing remain open |
| Authorization | Owner/workspace filters on protected resources, admin allowlist, paid entitlement checks, approval-scoped Work actions | Extensive local API contracts; full route-by-route authorization matrix and live org testing remain open |
| Production startup | Rejects weak/repetitive/placeholder session keys, wildcard or malformed/non-HTTPS CORS origins, and non-PostgreSQL databases | Focused production tests pass; secret-manager integration is external |
| Rate limiting | Redis-backed atomic limits in production; auth/webhook buckets; fails closed with 503 on Redis errors; proxy headers trusted only for configured hops | Local injected Redis/identity tests; distributed load acceptance remains open |
| HTTP boundary | Request IDs, MIME sniffing denial, frame denial, referrer and permissions policies, API HSTS in production | Local response tests; real TLS/ingress validation remains open |
| Browser boundary | Unprivileged same-origin frontend proxy applies CSP without unsafe-eval, frame/object denial, opener isolation, referrer/content-type and permissions policies | Source/manifest contracts pass; container and real TLS-ingress header preservation remain open |
| External retrieval | URL scheme/host/port validation, private/local-address rejection, redirect revalidation and bounded response sizes in browser, News and provider adapters | Controlled SSRF/error tests; DNS rebinding and cloud metadata penetration testing remain open |
| Tool execution | Server-side schemas, allowlisted capabilities, scoped permissions, Decisions for consequential actions, durable audit/evidence and bounded retries | Local Work/Code tests; real sandbox and multi-system provider acceptance remain open |
| Code execution | Default-off execution, Docker backend contract, path/content/secret checks, resource/time limits and independent verification evidence | Docker-dependent acceptance has not passed in this environment |
| Files/artifacts | Upload size/type/path validation, owner-scoped access, versioning and digest checks for protected generated outputs | Local filesystem tests; multi-node object-store permissions and restore remain open |
| Secrets | Server-side environment configuration, redacted provider errors, no credentials in client bundles by design; source-candidate scan found no committed candidate secret files | No production secret-manager scan/rotation drill or managed-secret evidence yet |
| Dependencies | CI now audits installed Python packages and the locked frontend tree; vulnerable JWT/vector dependencies were removed and fixed releases were pinned | Local audits are clean; image/SBOM and hosted-CI evidence remain open |
| Billing/webhooks | Signature verification, idempotency and backend entitlement enforcement | Controlled tests only; payments run in Saker Code (Paddle) |
| Deployment | Non-root containers/pods, no service-account token mount, dropped capabilities, no privilege escalation, resource limits, readiness and exact runtime heartbeat probes | Manifest contracts pass; cluster admission/runtime evidence remains open |
| Network isolation | Falcon-scoped default deny; edge-to-frontend and frontend-to-API ingress; DNS, labelled datastore and public provider-port egress; private/link-local/metadata ranges excluded | Seven policy contracts pass; actual CNI enforcement and environment-owned managed-service CIDRs remain open |
| Recovery | Guarded PostgreSQL and local-storage backup/verify/restore tooling, non-overwrite and safe archive paths | Local tests only; consistent production-like restore drill remains open |

## Finding resolved in this review

**SR-2026-01 — insufficient production configuration validation (High).**
Previously, a one-character `SECRET_KEY` and a production SQLite URL could pass
the application startup checks. Production now requires a non-placeholder,
non-repetitive secret of at least 32 characters, explicit HTTPS origins without
credentials/path/query/fragment, and PostgreSQL. `.env.example` now exposes the
Redis, proxy, rate-limit, storage path and upload-size settings operators must
configure. Regression tests cover weak/repeated/placeholder keys, unsafe origins,
SQLite rejection and a valid bounded configuration.

**SR-2026-02 — vulnerable runtime dependencies (High).** The local audit found
known issues in the previous JWT, embedded vector-store and supporting package
set. Falcon now uses PyJWT, a durable tenant-scoped database embedding adapter,
and fixed cryptography, PDF, certificate and test-runtime releases. The vector
adapter joins caller transactions so document records and embeddings are
atomic. `pip-audit` and `npm audit` now pass locally and are mandatory CI gates.
The database adapter intentionally ranks a tenant's candidate rows in-process;
a managed vector provider remains an operational scalability requirement for
large corpora, not a hidden claim of unlimited scale.

## Open release blockers

1. **Real sandbox isolation (Critical):** Docker-dependent Code execution,
   resource/egress constraints and hostile repository acceptance are not proven
   on an available daemon or production runtime.
2. **Production network and secret controls (High):** baseline Kubernetes policy
   now exists, but actual CNI enforcement, environment-specific managed-service
   CIDRs, managed secret injection, image signature/admission policy, vulnerability
   scanning and rotation evidence are not present from a target cluster.
3. **Live external actions (High):** OAuth connectors, browser/computer actions,
   booking, billing and public communications lack complete approved-account
   journeys with revocation, idempotency, receipts and recovery.
4. **Multi-tenant adversarial review (High):** local ownership tests exist, but
   an independent route inventory, IDOR test campaign and production-like org/
   role penetration test are still required.
5. **Data protection lifecycle (High):** retention/deletion, export, backup
   encryption, key ownership, legal policy and consistent DB/artifact restore
   need target-environment validation.
6. **Supply chain (High):** local dependency audits are clean and CI gates now
   enforce them, but hosted CI/container execution, image/SBOM scanning and
   action pinning by commit SHA remain release requirements.
7. **Browser ingress acceptance (Medium):** the frontend container now defines a
   tested Content-Security-Policy and related headers, but container execution
   and real TLS-ingress header preservation/HSTS are not established here.
8. **Distributed abuse/load behavior (Medium):** Redis fail-closed behavior is
   locally tested; sustained cross-replica load, quota exhaustion and alerting are not.

## Required acceptance before launch

- Run the full hosted CI workflow for one immutable release and retain evidence.
- Perform dependency, container, secret and SBOM scans; triage every critical/high result.
- Execute an independent authorization/IDOR and SSRF/prompt-injection/tool-policy review.
- Prove sandbox escape, resource and network boundaries with hostile fixtures.
- Verify TLS, HSTS, CORS, proxy identity, CSP and rate limiting through the real ingress.
- Complete live OAuth, billing and consequential Work journeys using approved test resources.
- Rehearse consistent encrypted backup/restore and release rollback.
- Confirm audit logs, monitoring and alerts contain no credentials or private payloads.

Unresolved Critical or High findings block production approval. External owners
may accept business risk only through a recorded launch decision; acceptance
does not convert an unimplemented or insecure control into a pass.

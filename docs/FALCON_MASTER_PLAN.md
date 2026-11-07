# Falcon AI — canonical product and engineering plan

**Status:** working baseline for the cleaned repository, not a claim of production completion.  
**Last reviewed:** 2026-10-19

## Product contract

Falcon is a finance-first, agentic execution platform. It should help users reach outcomes, not make them manually choose every tool. A single orchestration/kernel layer interprets intent, selects a suitable model and tools, enforces permissions, tracks execution, verifies results, and explains what it did. Specialist surfaces share that kernel and the same identity, projects, artifacts, audit trail, and usage controls.

### Primary navigation and surfaces

The compact Falcon AI sidebar has exactly four primary entries: **New, Projects, Library, Customize**. Falcon Code is a separate, full coding workspace selected from the Falcon brand switcher, not a fifth sidebar item. Finance, Maps, News, settings, account and secondary tools remain discoverable through the secondary More/account areas. The UI should be premium, restrained, dark-first, responsive, keyboard-accessible, and consistent across surfaces. Keep themes tokenized rather than scattering hard-coded colors.

- **Chat:** conversational interface, streamed answers, history, attachments, source citations, suggested follow-ups, and automatic tool routing.
- **Kernel / intelligence:** intent classification, planning, model selection, tool registry, authorization, context assembly, retries, timeouts, cost/usage controls, trace events, result verification, and safe fallback.
- **Falcon Code:** repository-aware coding agent with explicit workspace boundaries, file tree, editor, diffs, terminal/test execution, change proposals, approval for risky writes, checkpoints, and proof from actual command results. Never claim a command or test ran if it did not.
- **Falcon Work:** durable jobs and missions with progress events, pause/resume/retry/cancel, approvals, background scheduling, browser/connector execution, deliverables, and auditable proof.
- **Finance:** market/fundamental data with freshness and entitlement labels, calculations, valuation, portfolio/watchlists, risk disclosures, source provenance, and downloadable artifacts.
- **Maps:** geocoding, places and directions via configured providers, with clear unavailable states when credentials are absent.
- **News / research:** licensed/configured feeds and web research, dated source links, deduplication, summaries that separate source facts from model synthesis, and visible source limitations.
- **Artifacts / Projects:** durable, editable outputs linked to conversations and runs, with ownership, versions, and safe deletion.
- **Platform:** auth, MFA/session controls, role/permission boundaries, plan entitlements, metering, billing webhooks, connectors, secret handling, observability, backup/recovery, and deployment health.

## Architecture boundaries

Keep a modular monolith until measured load justifies service extraction:

1. `app/api/` — HTTP contracts, validation, auth dependencies and status codes; no duplicate business logic.
2. `app/services/` — business workflows and domain rules.
3. `app/agents/` and `app/intelligence/` — planning/orchestration and tool selection, with one canonical execution contract.
4. `app/providers/` — model/provider adapters, normalized errors, timeouts and failover.
5. `app/tools/` and connector packages — explicit schemas, authorization and auditable tool calls.
6. `app/models.py`, migrations and repositories — durable state; production must not rely on process-local memory for durable jobs or rate limiting.
7. `frontend/src/lib/api.ts` — shared API transport; UI components render states and call typed domain functions rather than duplicating endpoint logic.
8. `frontend/src/components/` — reusable product surfaces; shared design tokens live in stylesheets and theme settings.

Avoid a risky big-bang rewrite. Preserve working APIs and migrations while incrementally moving duplicate orchestration into one documented contract. Every consolidation must include reference searches, compatibility tests and rollback instructions.

## Security and reliability rules

- Never commit `.env`, API keys, tokens, private keys, database dumps, user uploads, or generated logs.
- Keep `.env.example` non-secret and current. Fail closed for production secrets, CORS, auth, billing signatures, and write permissions.
- Treat model output, web pages, repositories, attachments, and connector data as untrusted input. Tool calls must be schema-validated and authorized server-side.
- Use read-only previews and explicit approval for destructive or externally visible actions. Do not execute arbitrary repository commands on the API server; use an isolated sandbox with quotas and timeouts.
- Do not report a feature as complete based only on a screen, stub, mock, or successful unit test. Require UI + API + persistence/permissions + failure behavior + integration evidence.
- Use idempotency and signature verification for billing webhooks; enforce plan limits on the server.
- Add request IDs, structured logs, redaction, health/readiness probes, backups and restore tests.

## Completion gates

A release candidate is ready only when:

1. Python compilation and linting pass for changed code.
2. Backend tests pass from a clean environment with documented dependencies.
3. Frontend tests, TypeScript checking and production build pass from the lockfile.
4. Migrations upgrade a fresh database and a supported existing database.
5. Auth, paid/free boundaries, write approvals, rate limits, CORS and secret handling have regression tests.
6. Chat, Code, Work, Finance, Maps and News have end-to-end tests against configured or explicitly mocked external providers.
7. Failure paths (missing API key, provider timeout, database loss, worker restart, rejected approval) are understandable and recoverable.
8. Deployment uses a secret manager, TLS, persistent database/object storage, background worker/scheduler, monitoring, backup and restore runbooks.
9. Live provider, OAuth, payment, browser and cloud behavior is tested in the actual target environment; local tests cannot prove these external integrations.

## Honest scope boundary

This repository is the application/orchestration platform. Provider adapters can call existing third-party models, and a local inference adapter may be configured, but that does **not** mean Falcon has trained its own frontier foundation model. Proprietary model training is a separate program requiring licensed data, reproducible training/evaluation, GPU infrastructure, model serving, safety evaluation and cost planning.

## Work order

1. Stabilize source tree, dependencies, secret hygiene and reproducible local startup.
2. Establish baseline test/build results and fix deterministic failures first.
3. Consolidate kernel/provider/tool contracts without breaking route compatibility.
4. Complete Code execution in a sandbox with approvals, diffs and evidence.
5. Complete Work durability, background worker recovery and audit evidence.
6. Verify Chat/research and Finance/Maps/News real-data flows and honest unavailable states.
7. Polish the design system and navigation only against working product behavior.
8. Complete billing/security/integration tests, deployment and operational runbooks.
9. Plan a separate, evidence-driven Falcon model training track.

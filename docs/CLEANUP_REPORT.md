# Falcon Repository Cleanup Report

Audit date: 2026-10-19. Source: user-provided `Falcon-ai.zip` uploaded 2026-10-18.

## Outcome

A source-focused working baseline was assembled at the project root. The original uploaded archive was left untouched. The delivery excludes generated dependency/build/cache state and local secrets; it preserves source code, tests, migrations, client source, environment templates and historical audit documents.

## Removed from the delivery copy

- `.git/` internals and editor-specific Git/Cursor indexing data. A new local Git repository can be initialized from this source baseline; no commit history was copied into the handoff ZIP.
- `.env` (local credentials/configuration), all installed `node_modules`, frontend/mobile/desktop `dist` outputs, Python bytecode, source maps, `__pycache__`, pytest caches and other compiled build output.
- `tests/test_falcon.db`, a generated test database.
- Root `package-lock.json`, which contained an empty package map and did not describe this Python root project. `frontend/package-lock.json` remains the lockfile for the active frontend.
- `frontend/cf-full.json`, byte-identical to `frontend/cloudfront-config.json`, and other CloudFront backup/current/update snapshots that represented deployment state rather than source. The retained `frontend/cloudfront-config.json` should be checked against the real AWS environment before deployment.
- Generated logs and `frontend/match.txt`.

## Preserved

- Backend modules, provider and agent implementations, all API routes, migrations, tests, frontend source, mobile/desktop/extension source, package manifests and lockfiles, Docker/deployment configuration, `.env.example`, and existing audit documentation.
- Existing specialized implementations including the standalone Code workspace, durable Work features, Finance, Maps, News, Artifacts, Projects and model/provider adapters. These were not blindly rewritten or deleted.

## Verification results from this environment

- `python -m compileall -q app migrations`: passed.
- Backend pytest: not verified. Test collection was blocked by the missing declared `redis` dependency; this environment had no network access to install it.
- Frontend production build: not verified. The dependency install did not complete correctly, leaving TypeScript unable to resolve several `@types` packages. This does not prove the source has a TypeScript defect; rerun `npm ci` on a networked developer machine.
- External provider integrations, OAuth, Stripe, live finance entitlements, Maps, browser actions, cloud workers and production deployment were not exercised.

## Architecture notes

The backend is already organized into multiple API, service, agent, provider, billing, and domain modules. However, more than one orchestration path remains and must be consolidated carefully with compatibility tests. A full rewrite without test coverage would risk breaking durable Work and Finance paths. The frontend already has a separate Code workspace and compact primary navigation; keep and improve those implementations rather than generating a duplicate application.

The canonical product and architecture acceptance criteria are in [`FALCON_MASTER_PLAN.md`](FALCON_MASTER_PLAN.md). The working setup and test blockers are in [`WORKING_BASELINE.md`](WORKING_BASELINE.md).

**This is a cleaned development baseline, not a production-ready release.** A feature is complete only when its UI, backend, permissions, execution, persistence, failure states and tests work together with evidence.

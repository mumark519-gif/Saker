# Kernel AI — Acceptance Criteria

This document is retained as the launch acceptance checklist. The master audit adds file-level evidence:
see [MASTER_FEATURE_AUDIT.md](/D:/KERNEL%20AI/docs/MASTER_FEATURE_AUDIT.md),
[MASTER_COMPLETION_ROADMAP.md](/D:/KERNEL%20AI/docs/MASTER_COMPLETION_ROADMAP.md),
[PRODUCTION_BLOCKERS.md](/D:/KERNEL%20AI/docs/PRODUCTION_BLOCKERS.md),
[EXTERNAL_CONFIGURATION_CHECKLIST.md](/D:/KERNEL%20AI/docs/EXTERNAL_CONFIGURATION_CHECKLIST.md), and
[RELEASE_READINESS.md](/D:/KERNEL%20AI/docs/RELEASE_READINESS.md).

## Definition of complete

Kernel AI is complete only when real end-to-end flows work: register → subscribe (or free entitlements) → connect repo → edit in IDE → run agent with real tools → verify changes. Looking polished or returning chatbot text is not completion.

## Status labels

- `COMPLETE AND VERIFIED`
- `IMPLEMENTED BUT NOT VERIFIED`
- `PARTIALLY IMPLEMENTED`
- `BLOCKED BY EXTERNAL DEPENDENCY`
- `NOT IMPLEMENTED`

## Critical flows

| ID | Flow | Pass condition |
|---|---|---|
| A | Register / login | User created; session established; protected API works |
| B | Create project | Project persisted in Postgres |
| C | IDE edit files | File tree + Monaco edit + save round-trip |
| D | AI ask/edit | Streaming response from configured provider |
| E | Kernel Agent task | Full-screen agent plans/tools/verifies; no false success claims |
| E2 | Kernel IDE sidebar agent | Same shared engine with open-file/selection context |
| F | Sandbox execute | Command runs in Docker jail or explicit blocker |
| G | GitHub import/commit/PR | Works with real credentials or fail-closed |
| H | Billing entitlements | Plan limits enforced; no fake production payments |
| I | Surface continuity | Tasks/history visible across Agent and IDE for same project |
| J | Deploy readiness | Health/ready; docs list remaining blockers honestly |

## Final report required fields

1. Features genuinely implemented
2. Features tested successfully
3. Test results
4. Security verification
5. Real AI provider integrations
6. GitHub integration status
7. Agent execution verification
8. Deployment status
9. Production URL (if deployed)
10. External credentials still required
11. Known defects
12. Remaining production blockers

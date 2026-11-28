# Kernel AI — A–Z completion report

**Updated:** 2026-11-20

## What shipped in this pass (in-repo)

| Area | Status |
|---|---|
| Hunk Keep refreshes remaining list | COMPLETE AND VERIFIED (unit) |
| IDE Approve → `approveTask` | COMPLETE AND VERIFIED (code) |
| SSE `done` on empty / awaiting_approval | COMPLETE AND VERIFIED (code) |
| post_tool `block` enforcement | COMPLETE AND VERIFIED (unit) |
| Fernet secret vault (+ legacy XOR decrypt) | COMPLETE AND VERIFIED (unit) |
| Kernel CLI (`apps/cli`) | IMPLEMENTED BUT NOT VERIFIED (needs live API+worker) |
| Tab ghost-text `/api/ai/inline-complete` + Monaco | IMPLEMENTED BUT NOT VERIFIED (needs provider key) |
| MCP resources/prompts + encrypted secrets | IMPLEMENTED BUT NOT VERIFIED |
| GitHub commit/import file cap 2000 | IMPLEMENTED BUT NOT VERIFIED; OAuth BLOCKED |
| Playwright smoke E2E | IMPLEMENTED BUT NOT VERIFIED (install browsers + running stack) |
| Desktop build script | IMPLEMENTED; installer BLOCKED without rustc |
| Railway Dockerfile + worker notes | IMPLEMENTED; live deploy BLOCKED until you create project |

## Acceptance flows (docs/ACCEPTANCE_CRITERIA.md)

| ID | Flow | Status |
|---|---|---|
| A | Register / login | COMPLETE AND VERIFIED (pytest) |
| B | Create project | COMPLETE AND VERIFIED |
| C | IDE edit files | IMPLEMENTED BUT NOT VERIFIED |
| D | AI ask/edit | BLOCKED BY EXTERNAL DEPENDENCY / keys when unset |
| E / E2 | Agent + IDE shared engine | COMPLETE AND VERIFIED (unit); live needs worker + keys |
| F | Sandbox execute | COMPLETE AND VERIFIED when Docker up |
| G | GitHub import/commit | BLOCKED BY EXTERNAL DEPENDENCY (OAuth) |
| H | Billing | Fail-closed Free unless Stripe configured |
| I | Surface continuity | IMPLEMENTED BUT NOT VERIFIED |
| J | Deploy readiness | Artifacts ready; production URL not claimed |

## You must still provide

1. `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`
2. At least one AI provider key
3. Railway project + domain (or other host)
4. Optional: Stripe keys (or stay Free-only)
5. Optional: Rust toolchain for signed desktop installers
6. Optional: SMTP for email verify/reset

## Explicit non-claims

- Pixel-perfect Cursor chrome clone
- Open VSX / VS Code marketplace proxy
- Live SSO / SCIM
- Auto-update + code-signed installers without certs

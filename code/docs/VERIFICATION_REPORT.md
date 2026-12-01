# Verification Report

**Updated:** 2026-11-20

## Latest automated runs

| Suite | Result | Notes |
|-------|--------|-------|
| pytest (diffing/hooks/vault) | Green in A–Z pass | See session logs |
| vitest / `npm run build` | Re-run as needed | |
| Playwright smoke | Scaffolded (`apps/web/e2e`) | Needs browsers + running web/API |

## Feature verification (honest)

| Feature | Classification |
|---------|----------------|
| Auth sessions + CSRF | Working and verified |
| Projects / files / sandbox execute | Working when Docker up |
| Cloud agent queue / leases | Working (needs worker process) |
| Kernel CLI | Implemented; live needs API |
| Tab ghost-text | Implemented; live needs provider |
| Fernet secret vault | Working and verified (unit) |
| MCP tools/resources/prompts/secrets | Implemented |
| Hunk Keep/Reject | Working and verified (unit) |
| Stripe checkout | Blocked by merchant config |
| Desktop signed installers | Blocked by Rust/certs |
| Full Cursor pixel clone | Not implemented (by design) |

## External blockers

1. Provider API keys for frontier models
2. Payment provider credentials (or Free-only)
3. Docker for full sandbox isolation
4. Rust toolchain for Tauri installers
5. GitHub OAuth app credentials
6. Railway project + domain DNS

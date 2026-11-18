# Verification Report

**Updated:** 2026-11-15

## Latest automated runs

| Suite | Result | Notes |
|-------|--------|-------|
| pytest (repo root `.venv`) | 29+ passed; git/uploads suite green | Mode, conversations, MCP, git, uploads |
| vitest | Landing test | Re-run as needed |
| `npm run build` | Green (2026-11-15 streaming/git pass) | tsc + vite |

## Feature verification (honest)

| Feature | Classification |
|---------|----------------|
| Auth sessions + CSRF | Working and verified |
| Projects / files / sandbox execute | Working and verified |
| Cloud agent queue / leases | Working and verified (needs worker process) |
| Mode-enforced tools | Working and verified (unit) |
| Conversations list/get/delete | Working and verified (API tests) |
| MCP server CRUD | Working; probe disconnected by design |
| Marketplace install persistence | Working (JSON file); not DB |
| Premium AppShell (scroll/collapse/resize) | Working but incomplete (visual QA pending) |
| Composer mode dropdown + plus menu | Working but incomplete |
| AgentActivity timeline | Working but incomplete |
| Customize / Automations pages | Working but incomplete |
| Live provider completions | Blocked by API keys |
| Stripe checkout | Blocked by merchant config |
| Desktop signed installers | Blocked by Rust/certs |
| Full Cursor/Claude/Codex parity | Not implemented |

## External blockers

1. Provider API keys for frontier models
2. Payment provider credentials
3. Docker for full sandbox isolation
4. Rust toolchain for Tauri installers
5. Alembic revision for new tables on Postgres deploys

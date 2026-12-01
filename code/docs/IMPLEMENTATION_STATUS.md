# Kernel AI — Implementation Status

**Updated:** 2026-11-20
**Last verified milestone:** A–Z completion pass — Keep hunk baseline, Fernet vault, Kernel CLI, Tab ghost-text API, MCP resources/prompts + secrets, Playwright smoke, Railway/desktop scripts (GitHub OAuth / Stripe / Rust still waiting)

## Legend

COMPLETE AND VERIFIED | IMPLEMENTED BUT NOT VERIFIED | PARTIALLY IMPLEMENTED | BLOCKED BY EXTERNAL DEPENDENCY | NOT IMPLEMENTED

## Live verification (this machine)

| Check | Result |
|---|---|
| Docker Desktop engine | COMPLETE AND VERIFIED when engine up |
| `kernel-sandbox:local` image | COMPLETE AND VERIFIED (when built) |
| Compose Postgres + Redis | COMPLETE AND VERIFIED (when compose up) |
| OpenAI / Anthropic / xAI / Google stream | BLOCKED BY EXTERNAL DEPENDENCY if keys empty |
| GitHub OAuth | BLOCKED BY EXTERNAL DEPENDENCY |
| Stripe checkout | BLOCKED BY EXTERNAL DEPENDENCY (`BILLING_PROVIDER=none`) |
| Desktop ConPTY / installer | BLOCKED BY EXTERNAL DEPENDENCY (Rust toolchain) |

## Product areas

| Area | Status |
|---|---|
| Auth / projects / files / cloud queue | COMPLETE AND VERIFIED |
| Shared agent engine | COMPLETE AND VERIFIED (unit) |
| Kernel CLI | IMPLEMENTED BUT NOT VERIFIED |
| Tab ghost-text autocomplete | IMPLEMENTED BUT NOT VERIFIED |
| Permission mode + approval resume | IMPLEMENTED BUT NOT VERIFIED |
| Hunk Keep/Reject | COMPLETE AND VERIFIED (unit) |
| `.kernel/hooks.json` pre/post tool | COMPLETE AND VERIFIED (unit) |
| Agent event SSE | IMPLEMENTED BUT NOT VERIFIED |
| Fernet secret vault | COMPLETE AND VERIFIED (unit) |
| MCP tools + resources/prompts + secrets | IMPLEMENTED BUT NOT VERIFIED |
| Docker sandbox / fleet | COMPLETE AND VERIFIED when Docker up |
| GitHub commit/push (≤2000 files) | IMPLEMENTED BUT NOT VERIFIED; OAuth BLOCKED |
| Billing Stripe path | IMPLEMENTED; live BLOCKED |
| Playwright E2E smoke | IMPLEMENTED BUT NOT VERIFIED |
| Railway deploy artifacts | IMPLEMENTED; live deploy BLOCKED |
| Cursor pixel UI clone | NOT IMPLEMENTED (by design) |

## How to re-verify

```powershell
docker compose -f infra/docker/docker-compose.yml up -d
pip install -r apps/api/requirements.txt
$env:PYTHONPATH="apps/api"
.\.venv\Scripts\python.exe -m pytest tests -q
cd apps/web; npm test; npm run build
```

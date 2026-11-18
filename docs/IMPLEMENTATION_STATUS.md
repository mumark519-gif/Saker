# Kernel AI — Implementation Status

**Updated:** 2026-11-17  
**Last verified milestone:** Premium Cursor-class gap close — shared IDE engine for ask/plan/agent, permission modes, plan handoff, hunk Keep/Reject, Cmd+K checkpoints, hooks.json, faster agent SSE (GitHub OAuth / Stripe still waiting)

## Legend

COMPLETE AND VERIFIED | IMPLEMENTED BUT NOT VERIFIED | PARTIALLY IMPLEMENTED | BLOCKED BY EXTERNAL DEPENDENCY | NOT IMPLEMENTED

## Live verification (this machine)

| Check | Result |
|---|---|
| Docker Desktop engine | COMPLETE AND VERIFIED (`docker info` OK) |
| `kernel-sandbox:local` image | COMPLETE AND VERIFIED (smoke `python -c` + pytest) |
| Compose Postgres + Redis | COMPLETE AND VERIFIED (healthy on 5432/6379) |
| Sandbox `run_command` | COMPLETE AND VERIFIED (`test_docker_sandbox_live`) |
| Fleet provision/terminate | COMPLETE AND VERIFIED (`test_docker_sandbox_live`) |
| OpenAI / Anthropic / xAI / Google stream | COMPLETE AND VERIFIED (`tests/live/test_live_providers.py`) |
| GitHub OAuth | BLOCKED BY EXTERNAL DEPENDENCY (client id/secret empty) |
| Stripe checkout | BLOCKED BY EXTERNAL DEPENDENCY (`BILLING_PROVIDER=none` / no Stripe keys) |
| Desktop ConPTY binary | BLOCKED BY EXTERNAL DEPENDENCY (Rust toolchain) |

## Product areas

| Area | Status |
|---|---|
| Auth / projects / files / cloud queue | COMPLETE AND VERIFIED |
| Shared agent engine | COMPLETE AND VERIFIED (unit); live AI path unblocked by keys |
| IDE ask/plan/review via shared engine | IMPLEMENTED BUT NOT VERIFIED |
| Permission mode (ask/yolo) + approval resume | IMPLEMENTED BUT NOT VERIFIED |
| Plan handoff → Build with Agent | IMPLEMENTED BUT NOT VERIFIED |
| Hunk Keep/Reject + DiffEditor | COMPLETE AND VERIFIED (unit) |
| Cmd+K inline edit checkpoints | IMPLEMENTED BUT NOT VERIFIED |
| `.kernel/hooks.json` pre/post tool | COMPLETE AND VERIFIED (unit) |
| Agent event SSE (0.4s poll) | IMPLEMENTED BUT NOT VERIFIED |
| Docker sandbox / fleet | COMPLETE AND VERIFIED |
| True SSE streaming | COMPLETE AND VERIFIED (live providers) |
| IDE LSP / DAP / PTY / extensions | IMPLEMENTED BUT NOT VERIFIED (host tooling dependent) |
| GitHub commit/push UI+API | IMPLEMENTED BUT NOT VERIFIED; OAuth BLOCKED |
| Billing Stripe path | IMPLEMENTED; live BLOCKED |
| Cursor pixel UI clone | NOT IMPLEMENTED (by design) |

## How to re-verify

```powershell
docker compose -f infra/docker/docker-compose.yml up -d
docker build -t kernel-sandbox:local -f infra/docker/sandbox/Dockerfile infra/docker/sandbox
.\.venv\Scripts\python.exe -m pytest tests/test_docker_sandbox_live.py tests/live -m live -q
```

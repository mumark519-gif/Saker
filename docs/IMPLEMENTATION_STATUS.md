# Kernel AI — Implementation Status

**Updated:** 2026-11-13  
**Last verified milestone:** Cloud autonomous execution foundation (Postgres lease queue + worker)

## Legend

- COMPLETE AND VERIFIED
- IMPLEMENTED BUT NOT VERIFIED
- PARTIALLY IMPLEMENTED
- BLOCKED BY EXTERNAL DEPENDENCY
- NOT IMPLEMENTED

## Platform

| Area | Status | Evidence |
|---|---|---|
| Dual surfaces Agent + IDE | COMPLETE AND VERIFIED | Routes `/agent`, `/ide/:id`; shared engine |
| Shared agent engine | COMPLETE AND VERIFIED | `apps/api/app/agent/` |
| Auth sessions + CSRF | COMPLETE AND VERIFIED | pytest auth |
| Projects + files | COMPLETE AND VERIFIED | pytest projects/files |
| Cloud task queue (enqueue, lease, heartbeat, recover) | COMPLETE AND VERIFIED | `test_cloud_queue.py` |
| Background worker | COMPLETE AND VERIFIED (unit path) | `apps/worker/worker.py`; needs process running in ops |
| Pause / resume / cancel | COMPLETE AND VERIFIED | API + queue tests |
| Browser-independent enqueue | COMPLETE AND VERIFIED | `POST /api/agent/tasks` returns queued without awaiting run |
| Docker sandbox | BLOCKED BY EXTERNAL DEPENDENCY | Docker engine often unavailable locally |
| Isolated cloud VM/sandbox fleet | PARTIALLY IMPLEMENTED | Local Docker sandbox design; no multi-tenant fleet yet |
| Object storage artifacts | PARTIALLY IMPLEMENTED | Local `data/artifacts/{task_id}` |
| Live provider AI | BLOCKED BY EXTERNAL DEPENDENCY | Needs API keys |
| GitHub OAuth | BLOCKED BY EXTERNAL DEPENDENCY | Needs OAuth app |
| Billing capture | BLOCKED BY EXTERNAL DEPENDENCY | Provider unset |
| Railway production | NOT IMPLEMENTED | Config scaffolding only |
| LSP / marketplace / real PTY / debugger UI | NOT IMPLEMENTED | Honest non-claims in UX |

## Cloud autonomy acceptance (spec tests A–G)

| Test | Status |
|---|---|
| A Close browser, task continues | IMPLEMENTED BUT NOT VERIFIED (architecture supports; needs live worker + provider) |
| B User machine off | IMPLEMENTED BUT NOT VERIFIED (same; requires hosted worker) |
| C Worker restart / lease recovery | COMPLETE AND VERIFIED (lease reclaim unit test) |
| D Reconnect other device | PARTIALLY IMPLEMENTED (task/events APIs + polling UI) |
| E Real coding task end-to-end | BLOCKED BY EXTERNAL DEPENDENCY (keys + sandbox) |
| F Cancel terminates safely | PARTIALLY IMPLEMENTED (cancel flag + worker checks; process kill in sandbox pending Docker) |
| G Provider failure reporting | COMPLETE AND VERIFIED (engine ProviderError → failed event) |

## Next priorities

1. Hosted Postgres + always-on worker on Railway
2. Live AI keys + real E2E cloud task
3. Hardened sandbox fleet / resource limits enforcement at container layer
4. IDE free-drag splitters + richer nesting polish

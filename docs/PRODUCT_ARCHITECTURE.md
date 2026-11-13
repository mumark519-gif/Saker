# Kernel AI — Product Architecture

## Surfaces

| Surface | Purpose | Entry |
|---|---|---|
| Public website | Marketing, pricing, download, legal | `/`, `/product`, `/pricing`, … |
| Web application | Authenticated coding platform | `/app/*` |
| Kernel Agent | Autonomous cloud tasks | `/app/agents` + legacy `/agent` |
| Kernel IDE | Browser IDE + sidebar agent | `/app/ide/:projectId` + legacy `/ide/:id` |
| Desktop (Tauri) | Native Windows (macOS/Linux planned) | `apps/desktop` |

## Shared backend

FastAPI (`apps/api`) owns auth, projects, files, AI gateway, agent queue/worker, billing/credits, GitHub.

## Principles

- One shared agent engine for Agent + IDE.
- Cloud tasks are worker-owned (leases), not browser-owned.
- Payments and providers fail closed without credentials.
- Desktop reuses the React UI; native I/O via Tauri adapters only.

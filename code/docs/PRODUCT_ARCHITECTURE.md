# Saker Code — Product Architecture

## Surfaces

| Surface | Purpose | Entry |
|---|---|---|
| Public website | Marketing, pricing, download, legal | `/`, `/product`, `/pricing`, … |
| Web application | Authenticated coding platform | `/app/*` |
| Saker Code agent | Autonomous cloud tasks | `/app/agents` + legacy `/agent` |
| Saker Code IDE | Desktop-only IDE + sidebar agent | `/app/ide/:projectId` in Tauri; web opens download gate |
| Desktop (Tauri) | Native Windows (macOS/Linux planned) | `apps/desktop` |

## Shared backend

FastAPI (`apps/api`) owns auth, projects, files, AI gateway, agent queue/worker, billing/credits, GitHub.

## Principles

- One shared agent engine for Agent + IDE.
- Cloud tasks are worker-owned (leases), not browser-owned.
- Payments and providers fail closed without credentials.
- Desktop reuses the React UI; native I/O via Tauri adapters only.

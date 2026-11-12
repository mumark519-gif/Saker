# Kernel AI — Implementation Roadmap

## Dual product surfaces

Kernel AI ships two top-level experiences on one shared agent engine:

1. **Kernel Agent** (`/agent`) — autonomous task workspace
2. **Kernel IDE** (`/ide/:projectId`) — professional IDE + agent sidebar

Shared: runtime, model orchestration, tools, sandbox, permissions, task lifecycle, usage, project context.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Repository audit + docs | COMPLETE |
| 2 | Core architecture + UI shell (Agent + IDE) | IN PROGRESS |
| 3 | Auth, database, users | IN PROGRESS |
| 4 | Professional IDE workspace | IN PROGRESS |
| 5 | Multi-model AI infrastructure | IN PROGRESS |
| 6 | Autonomous coding agent (shared engine) | IN PROGRESS |
| 7 | Secure sandbox + terminal | IN PROGRESS |
| 8 | GitHub integration | IN PROGRESS |
| 9 | Subscriptions, usage, billing | IN PROGRESS |
| 10 | Security, testing, reliability | IN PROGRESS |
| 11 | Railway deployment | PENDING |
| 12 | Production acceptance | PENDING |

## External dependencies

- PostgreSQL (Docker Compose or managed)
- Docker engine for sandbox image
- OpenAI / Gemini / Anthropic / xAI API keys
- GitHub OAuth app
- Billing provider eligibility
- Railway project + DNS

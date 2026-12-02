# Saker Code — Architecture

## Product

Saker Code is an AI-powered coding platform with **two distinct top-level experiences** sharing one agent engine:

1. **Saker Code agent** — full-screen autonomous coding agent workspace (delegate substantial tasks without living in the IDE).
2. **Saker Code IDE** — desktop-only professional IDE with explorer, Monaco, terminal, Git, diagnostics, native local filesystem access, and an integrated agent sidebar.

Both surfaces share the same runtime, tools, permissions, project context, and task history. Users can move between Agent and IDE without losing project context.

## System diagram

```mermaid
flowchart TB
  AgentUI[SakerAgent_UI]
  IdeUI[SakerIDE_UI]
  AgentUI --> API[FastAPI]
  IdeUI --> API
  API --> Engine[SharedAgentEngine]
  Engine --> Tools[ToolRegistry]
  Tools --> Files[FileOps]
  Tools --> Sandbox[DockerSandbox]
  Tools --> Git[GitTools]
  API --> DB[(Postgres)]
  API --> Providers[AI_Adapters]
  API --> GitHub[GitHub_API]
  API --> Billing[Billing_Interface]
  Worker[AgentWorker] --> Engine
  Worker --> Queue[(PostgresTaskLeases)]
  API --> Queue
```

## Cloud autonomous execution

- `POST /api/agent/tasks` **enqueues only** (returns `queued`). It does not await the agent loop.
- `apps/worker/worker.py` claims tasks with **leases + heartbeats**, runs the shared engine, and recovers abandoned leases.
- Pause / resume / cancel are persisted; UI polls task + events so reconnecting devices restore state.
- Artifacts land under `data/artifacts/{task_id}` (local object-store stand-in).
- Sandbox remains Docker fail-closed; Railway app hosting alone is not a secure sandbox.


## Two surfaces, one engine

| Concern | Saker Code agent | Saker Code IDE | Shared |
|---|---|---|---|
| Primary UX | Task queue, plan, progress, results | Editor-first coding | Agent runtime |
| Navigation | Agent home / tasks / history | Explorer / tabs / panels | Project selector |
| Context | Project + goal | Open files, selection, cursor | Project workspace FS |
| Capabilities | Full tool use + approvals | Same tools via sidebar | Model orchestration |

Do **not** implement Agent as an enlarged chat window or IDE sidebar as a basic chatbot. Both perform genuine coding operations (read/edit/search/test/execute).

## Repository layout

```
apps/api/          FastAPI (auth, projects, files, AI, shared agent, billing, github)
apps/web/          Vite React — landing, dashboard, /agent, /ide, settings
apps/worker/       Background agent job worker
infra/docker/      Postgres, Redis, sandbox image
docs/              Architecture and ops
tests/             API, agent, security, billing tests
```

## Backend modules

| Module | Responsibility |
|---|---|
| `auth` | Registration, login, sessions, verify/reset |
| `projects` | Projects and workspace metadata |
| `files` | Bounded workspace file tree R/W |
| `ai` | Model registry + provider adapters + streaming |
| `agent` | Shared engine: lifecycle, tools, events, cancel, cost |
| `sandbox` | Docker isolation; fail closed if unavailable |
| `github` | Server-side tokens; import/commit/PR |
| `billing` | Free/Pro/Max/Enterprise entitlements |
| `audit` | Structured audit events |

## Data model notes

- `agent_tasks.surface` ∈ `{agent, ide}` — which UI originated the task
- Conversations may bind to a project and optional surface context
- Usage events track tokens/cost per user/model
- GitHub tokens encrypted at rest; never returned to browser

## Security boundaries

- Passwords hashed (bcrypt)
- httpOnly session cookies + CSRF
- Secrets only in env / encrypted server storage
- Agent execution never on API host process
- Path traversal and command injection defenses

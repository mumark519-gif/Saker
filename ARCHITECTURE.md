# Saker architecture

Saker is two products that share one brand, one design system and one way of working: an AI does the work, then an independent check decides whether it's proven.

```mermaid
flowchart LR
  subgraph Internet
    U[People]
  end
  U -->|HTTPS| C[Caddy<br/>TLS and routing]
  C -->|saker.llc, code.saker.llc| CW[code-web<br/>website + Saker Code app]
  C -->|work.saker.llc| WW[work-web<br/>Saker Work app]
  CW -->|/api, /ready| CA[code-api<br/>FastAPI]
  WW -->|/api| WA[work-api<br/>FastAPI]
  CA --> PG[(Postgres<br/>saker_code)]
  WA --> PG2[(Postgres<br/>saker_work)]
  CA --> R[(Redis)]
  WA --> R
  CK[code-worker<br/>background agents] --> PG
  CK --> R
  WK[work-worker<br/>task runner] --> PG2
  WS[work-scheduler<br/>routines] --> PG2
  CA & CK & WA & WK --> M[Model providers<br/>Anthropic, OpenAI, Google, xAI]
  WA --> G[Google Workspace<br/>Gmail, Calendar, Drive]
  CA --> GH[GitHub]
  CK --> SB[Test sandboxes]
```

## Products

| | Saker Work (`work/`) | Saker Code (`code/`) |
|---|---|---|
| What it does | Everyday tasks: research, reports, email and calendar work | Software: chat, background agents, IDE |
| Backend | FastAPI, SQLAlchemy, Alembic | FastAPI, SQLAlchemy, Alembic |
| Background work | `scripts.worker` runs tasks, `scripts.scheduler` runs routines | `apps/worker/worker.py` runs agents with leases and heartbeats |
| Frontend | React + Vite (`frontend/`) | React + Vite (`apps/web/`), also serves the website |
| Desktop | — | Tauri IDE (`apps/desktop/`) |
| Terminal | — | `apps/cli/saker_cli.py` |
| Proof | `app/services/work_core.py`, `work_proof.py` | `apps/api/app/agent/proof.py` |
| Billing unit | Verified tasks per month (`work_usage.py`) | Credits (`services/credits.py`), free on your own key |

## How a task is proven

1. **Plan.** The model proposes steps; each step declares the evidence it needs.
2. **Act.** Steps run with hard limits on time, model calls and cost. Anything that acts outside Saker (sending email, creating events, changing code) is drafted first and waits for the owner's approval of the exact content.
3. **Check.** An independent verifier, not written by the agent, checks every step's evidence (Work) or runs the project's tests in a sandbox (Code). A failed check triggers a bounded repair cycle.
4. **Record.** A proven task gets a receipt with a fingerprint of the proof. Receipts can be shared as signed, revocable public links that show what was checked but never the work itself.

## Trust boundaries

- **Secrets:** OAuth tokens and user-supplied model keys are encrypted at rest with keys derived from each product's secret; they are never sent to the browser.
- **Approvals:** approval is bound to a hash of the exact action, so changing a draft after approval invalidates it.
- **Production guards:** both APIs refuse to start in production with SQLite, default secrets or (Saker Work) no real model provider. Test-only providers cannot be enabled in production.
- **Google scopes:** launch scopes avoid Google's restricted categories; inbox reading is opt-in after CASA review.
- **Public endpoints:** shared receipts and the status page expose no customer data; receipt links are signed, revocable and rate limited.

## Repository layout

```
saker/
├── work/            Saker Work (backend, frontend, migrations, infra, tests)
├── code/            Saker Code (api, worker, web + website, desktop, cli, tests)
├── deploy/          One-command production stack for both products
├── .github/         CI per product, desktop release workflow, Dependabot
├── ARCHITECTURE.md  This document
├── LAUNCH.md        Company, payments, Google verification and launch steps
└── README.md        Overview, local development, deploy and tests
```

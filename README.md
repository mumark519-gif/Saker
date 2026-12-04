# Saker

Saker is an AI that gets work done and proves it. It ships as two products from Falcon:

| Product | Folder | What it does |
| --- | --- | --- |
| **Saker Work** | [`work/`](work) | Hand Saker a task: research, reports, email, calendar, documents. Choose **Work** (Saker plans and finishes on its own) or **Cowork** (Saker shows each step and you approve, steer or take over). Switch between them mid-task. |
| **Saker Code** | [`code/`](code) | An AI coding product: chat and background agents in the browser, and the IDE as a desktop app for Windows, macOS and Linux. Agents prove a change works (tests run in a sandbox) before they call it done. |

The two apps share one brand, one account model and one switch: **Saker | Code** at the top of the sidebar moves between them, the way you move between a chat product and its coding product.

## What makes Saker different

- **Proof of work.** A task is only "done" when every step has evidence and an independent check passes. Otherwise it says "Done, not proven".
- **Shareable receipts.** Send anyone a link to a verified receipt. They see the steps checked, evidence counts and a fingerprint of the proof, never your files. You can turn the link off at any time.
- **Work and Cowork in one switch.** The same task can run hands-off or step by step, and you can flip it while it runs.
- **Approval-gated actions.** Anything that sends or creates something (an email, a calendar event) is drafted first and waits for you.
- **Checked against what you asked.** Saker turns each request into a checklist first; after the evidence check, an independent reviewer checks every item, Saker fixes gaps itself, and you can accept or reject the result.
- **Only verified work counts.** Saker Work's monthly allowance counts tasks that finished with proof and passed the review (or that you accepted); everything else is free. Saker Code credits match real model cost.
- **Proofs that can't be gamed.** Coding agents can't delete or skip tests to pass, and new code needs a new test.
- **Tool servers everywhere.** Connect Notion, Linear, Jira and others once (MCP, with sign-in); both products can use them.
- **Bring your own key.** Saker Code can use your own Anthropic, OpenAI, Google or xAI key, with no credits charged.
- **Standing instructions.** Tell Saker once how you work; it applies that to every step. Instructions never grant extra permissions.

## Repository layout

```
saker/
├── work/                 Saker Work
│   ├── app/              FastAPI backend: work engine, approvals, proof, connectors
│   ├── frontend/         React app: Work | Cowork, runs, proof, settings
│   ├── migrations/       Alembic migrations
│   ├── infra/            Docker, Kubernetes, Terraform, GCP; see infra/DEPLOYMENT.md
│   └── tests/            pytest suite and browser journeys (tests/e2e)
├── code/                 Saker Code
│   ├── apps/api/         FastAPI backend, agents, proof of done
│   ├── apps/worker/      Background agent worker
│   ├── apps/web/         React app and the Saker website (home, products, pricing, legal)
│   ├── apps/desktop/     Tauri desktop IDE
│   ├── apps/cli/         Saker Code in the terminal
│   └── tests/            pytest suite
├── deploy/               One-command production stack for both products
├── ARCHITECTURE.md       How the products fit together and how proof works
├── LAUNCH.md             Company, payments, Google verification and launch steps
├── Makefile              make install, make test, make deploy-check
└── .github/              CI per product, desktop releases, Dependabot
```

## Run locally

Both products use port 8000 for their API and 5173 for the web app by default, so run one at a time or change a port.

**Saker Work**

```bash
cd work
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add a model provider key
alembic upgrade head
uvicorn app.main:app --reload

cd frontend && npm ci && npm run dev
```

**Saker Code**

```bash
cd code
pip install -r apps/api/requirements.txt
cp .env.example .env          # add provider keys and APP_SECRET_KEY
PYTHONPATH=apps/api uvicorn app.main:app --app-dir apps/api --reload

cd apps/web && npm ci && npm run dev
```

## Deploy

Everything runs on one host with HTTPS: see [`deploy/README.md`](deploy/README.md).

```bash
cp deploy/.env.example deploy/.env   # fill in every value
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

For what's needed beyond code (company, banking, payments, Google verification, legal review), see [`LAUNCH.md`](LAUNCH.md). For how it all fits together, see [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Tests

```bash
make test          # everything, or run each suite:

# Saker Work
cd work && python -m pytest tests --ignore=tests/e2e
cd work/frontend && npm test && npm run build
cd work && E2E_CHROME_PATH=/path/to/chrome python -m pytest tests/e2e

# Saker Code
cd code && PYTHONPATH=apps/api python -m pytest tests -q
cd code/apps/web && npm test && npm run build
```

## History

This repository combines two earlier repositories with their full commit history:
`mumark519-gif/Falcon` (branch `falcon-work-focus`) became `work/`, and
`mumark519-gif/kernel-ai` (branch `falcon-build`) became `code/`.

## License

Each product keeps its own license: see [`work/LICENSE`](work/LICENSE) (MIT) and the license section of [`code/README.md`](code/README.md#license).

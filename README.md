# Saker

Saker is an AI that gets work done and proves it. It ships as two products from Falcon:

| Product | Folder | What it does |
| --- | --- | --- |
| **Saker Work** | [`work/`](work) | Hand Saker a task: research, reports, email, calendar, documents. Choose **Work** (Saker plans and finishes on its own) or **Cowork** (Saker shows each step and you approve, steer or take over). Switch between them mid-task. |
| **Saker Code** | [`code/`](code) | An AI coding product: chat, background agents, a browser IDE and a desktop IDE. Agents prove a change works (tests run in a sandbox) before they call it done. |

The two apps share one brand, one account model and one switch: **Saker | Code** at the top of the sidebar moves between them, the way you move between a chat product and its coding product.

## What makes Saker different

- **Proof of work.** A task is only "done" when every step has evidence and an independent check passes. Otherwise it says "Done, not proven".
- **Shareable receipts.** Send anyone a link to a verified receipt. They see the steps checked, evidence counts and a fingerprint of the proof, never your files. You can turn the link off at any time.
- **Work and Cowork in one switch.** The same task can run hands-off or step by step, and you can flip it while it runs.
- **Approval-gated actions.** Anything that sends or creates something (an email, a calendar event) is drafted first and waits for you.
- **Proven success rate.** The top bar shows the share of finished tasks that passed verification, not the share that claimed success.
- **Only verified work counts.** Saker Work's monthly allowance counts tasks that finished with proof; tasks that fail verification are free.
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
│   ├── apps/web/         React app and the shared Saker website (home, products, pricing)
│   ├── apps/desktop/     Tauri desktop IDE
│   └── tests/            pytest suite
└── .github/workflows/    CI for each product, triggered only by changes to its folder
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

For everything beyond code that's needed to go live (company, banking, payments, Google verification, legal and hosting), see [`LAUNCH.md`](LAUNCH.md).


| Service | Source | Guide |
| --- | --- | --- |
| Saker Work API and app | `work/infra/docker` | [`work/infra/DEPLOYMENT.md`](work/infra/DEPLOYMENT.md) |
| Saker Code API, worker, web and website | `code/Dockerfile`, `code/apps/web/Dockerfile` | [`code/README.md`](code/README.md#deploy) |

Link the two apps to each other per environment:

- Saker Work: `VITE_SAKER_CODE_URL`, `VITE_SAKER_SITE_URL`
- Saker Code: `VITE_SAKER_WORK_URL`, `VITE_SAKER_WORK_API_URL`

Never commit `.env` files or databases; `.env.example` in each folder lists every setting.

## Tests

```bash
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

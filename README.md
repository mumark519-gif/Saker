# Saker

**The AI that does the work for you.** Give Saker a task and it finishes it on its own cloud computer and browser, then hands back the result.

[Website](https://saker.llc) · [Try Saker](https://work.saker.llc) · [Download](https://saker.llc/download) · [Docs](https://saker.llc/documentation) · [Changelog](https://saker.llc/changelog) · [Status](https://saker.llc/status)

## Products

One account and one plan cover both.

| Product | Folder | What it does |
| --- | --- | --- |
| **Saker** | [`work/`](work) | Research, documents, spreadsheets, email and calendar tasks. Let it finish on its own, or approve each step. |
| **Saker Code** | [`code/`](code) | Chat and background coding agents in the browser, and Saker Editor in the desktop app. |

Saker also runs as a [desktop app](code/apps/desktop), a [Chrome extension](work/chrome-extension) and an [Android app](android) (not released yet).

## Repository layout

| Path | Contents |
| --- | --- |
| [`work/`](work) | Saker: FastAPI backend, React app, Chrome extension, migrations and tests |
| [`code/`](code) | Saker Code: API, worker, web app and website, desktop app, command line and tests |
| [`android/`](android) | Android app |
| [`deploy/`](deploy) | Deployment for both products |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | How the parts fit together |

## Run locally

Both products use port 8000 for the API and 5173 for the web app, so run one at a time or change a port.

**Saker**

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

## Test

```bash
make test
make lint
```

To deploy, see [`deploy/README.md`](deploy/README.md).

## Help and security

- **Help:** see [SUPPORT.md](SUPPORT.md) or email [support@saker.llc](mailto:support@saker.llc).
- **Vulnerabilities:** report them privately, as described in [SECURITY.md](SECURITY.md).
- **Changes:** see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Licensing differs by folder: see [`work/LICENSE`](work/LICENSE) and the license section of [`code/README.md`](code/README.md#license).

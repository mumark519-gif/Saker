# Saker

One account and one plan cover two products:

- **Saker Work** (`work/`): hand off a task (research, email, docs, files) and get it back done, with a proof receipt. Modes: Work (Saker finishes on its own) and Cowork (approve each step).
- **Saker Code** (`code/`): AI coding with background agents, Saker Editor (the desktop editor) and the marketing website.

Read `ARCHITECTURE.md` for the full picture and `deploy/README.md` for going live.

## Layout

| Path | What |
| --- | --- |
| `work/app` | Work backend (FastAPI, SQLAlchemy, Alembic in `work/migrations`) |
| `work/frontend` | Work web app (React + Vite). Hash routes in `src/work/WorkApp.tsx` |
| `code/apps/api` | Code backend (FastAPI). Billing source of truth for both products |
| `code/apps/web` | Code web app + marketing site (React + Vite). IDE in `src/pages/IdeWorkspace.tsx` |
| `code/apps/desktop` | Saker for desktop (Tauri): Saker Work as home, Saker Code from code.saker.llc with the editor, linked folders (`src-tauri/src/connect.rs`), native terminal, update check, Quick Entry, tray, `saker://` links (`src-tauri/src/shell.rs`) |
| `code/infra/extensions/catalog` | Reviewed extensions (themes, snippets, language packs) |
| `deploy/` | Production `docker-compose.yml`, Caddyfile, `.env.example` |

## Run and test

```bash
# Saker Code
cd code && PYTHONPATH=apps/api python -m pytest tests -q -p no:warnings
cd code/apps/web && npm test && npm run build        # build needs ~3.5 GB RAM
# Saker Work
cd work && python -m pytest tests --ignore=tests/e2e -q -p no:warnings
cd work && python -m ruff check --select F,I app scripts tests
cd work/frontend && npm test && npm run build
# Whole stack config
make deploy-check
```

All of these pass on `main`. Run the relevant ones before every commit.

## How the pieces connect

- **One sign-in.** People sign in on the Saker Work screen (Google, GitHub, email). Code's `/login` and `/signup` send them there; Work hands them back with a one-time link (`/auth/continue`). Signed with `SAKER_INTERNAL_TOKEN`, 2 minutes, single use. Code: `app/services/handoff.py`, `src/pages/AuthHandoff.tsx`. Work: `app/services/handoff.py`, `src/lib/sharedSignIn.ts`. Keep the two `handoff.py` files identical. In local dev it's off unless `VITE_SAKER_SHARED_SIGNIN=true`; the desktop app keeps its own email sign-in.
- **One plan.** Code's API owns billing. Work reads plans from `GET /api/internal/entitlements` with `X-Saker-Internal-Token`. Plans: Free, Pro $20, Max $100, Ultra $200, Team $40/seat, Enterprise from $60/seat; each has a 5-hour session limit and a weekly limit. Key $9 is legacy (no longer sold, old subscriptions still renew) (`code/apps/api/app/services/plans.py`). 1 credit = $0.0001 of model list price; keep allowances so a fully used plan never loses money. Payments go through Paddle (merchant of record, one worldwide price): `code/apps/api/app/services/payments.py`, `routers/billing.py`, and the `/checkout` page that opens Paddle.js. Work never takes payments; its checkout sends people to Code's plans page.
- **Saker Connect (your own computer).** `code/apps/web/public/saker-connect.mjs` (Node 22+, no dependencies) runs in a folder and holds a WebSocket to `/api/bridge/ws` (`routers/bridge.py`). Projects with `local_path` are on a computer: `services/files.py` and `sandbox.run_command` send their reads, writes, searches and commands there through `services/bridge.py` (Redis lists between API and worker; in-process when Redis is down). Pair with a one-time code from `POST /api/bridge/pair`; the script keeps a device token in `~/.saker/connect.json`.
- **Repos.** `POST /api/github/clone` does a real `git clone`; `POST /api/github/projects/{id}/publish` commits to a branch, pushes and opens the pull request. Folders can also be uploaded with `POST /api/projects/{id}/import`. Agents read web pages with the `fetch_url` tool (public addresses only, `services/webfetch.py`), and use `git_status`, `git_diff` and `create_pull_request` (`services/github_pr.py`, which works for cloned repos and for Saker Connect folders). The message bar has a branch picker for cloned repos (`POST /api/github/projects/{id}/checkout`).
- **Trust and models.** The first agent run in a folder or repo shows a trust card (`TrustCard.tsx`, trusted ids in preferences `trusted_projects`); naming a GitHub link or a folder in the message picks or clones it first (`lib/trust.ts`). Saker Connect asks the same question in the terminal. The model picker defaults to Auto; `auto` is turned into a real model when a request arrives (`registry.resolve_model_id`).
- **Design.** Warm dark palette (`#262624` background, `#1f1e1d` sidebar, green `#20b486` accent (light mode `#16a074`), `#4fbf8a` for proof), light mode `#faf9f5`. Code app pages use `src/components/ui/Page.tsx` (`pg-*` classes) to match Settings. Both message bars share the `sk-*` composer: one "+" menu, the same model picker (provider icon, name, lock when unavailable), mic, usage dial below the bar. Both sidebars collapse and resize the same way. The Work/Cowork switch shows only on New task and on a task.
- **Logo.** The cream S on a green gradient tile. Every logo file is built by `brand/build.py` from one drawing; masters are in `brand/`. In the apps use `SakerMark` (the logo) or `SakerGlyph` (just the S, only for "Thinking…"). Icons are cached for a year, so a new look needs a new `saker-v3` name.
- **Writing.** Plain, sentence-case UI text. No jargon, no raw IDs or JSON on screen, no browser `alert`/`confirm`/`prompt` (use the in-app dialogs: `useConfirm` in Work, `useIdeDialog` in Code).

## Rules for changes

- Work on a branch and open a pull request; `main` is what gets deployed.
- Never commit `.env`, `.db`, keys or tokens.
- Leave the Dependabot pull requests until after launch. Several are major upgrades (react-router 7, openai 3, vitest 5, lucide-react 1) that need testing one at a time.

## Still to do before launch (not code)

1. A Linux server with Docker (4 vCPU / 8 GB+), three domains, `deploy/.env` filled from `deploy/.env.example`, `/srv/saker/workspaces` created.
2. `docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build`
3. At least one model key (Anthropic, OpenAI, Google or xAI).
4. Google and GitHub sign-in on Saker Work; Google app verification for Gmail, Calendar, Drive.
5. Paddle: verified seller account, monthly and yearly prices for Key/Pro/Max/Team (`PADDLE_PRICE_*`), default payment link `/checkout`, webhook, API key and client token (see `deploy/README.md`).
6. SMTP for verification and password-reset email; `SENTRY_DSN` for errors; daily database backups.
7. Legal review of terms and privacy; desktop installers published from a `v*` tag (signing certificates when affordable).

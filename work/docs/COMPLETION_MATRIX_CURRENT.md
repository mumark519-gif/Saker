# Falcon completion matrix — current checkout (2026-11-02 night)

Statuses: `Not started` | `In progress` | `Implemented, not verified` | `Verified` | `Blocked`

Public launch target **31 Oct 2026 is past**. Work continues toward a dependable release cut; this file is evidence-based, not a launch certificate.

| Capability | Status | Evidence / notes | Acceptance criteria |
|---|---|---|---|
| Auth / sessions / MFA | Implemented, not verified | Routes + prior suite evidence in RELEASE_STATUS | Register/login/MFA/session revoke work against current source |
| Chat + streaming | Verified (controlled + smoke) | Prefs/chat API smoke; OpenAI 429 surfaces honest error after failover fix | Stream tokens, persist history, stop/cancel, sources when tools run |
| Custom instructions | Verified | Mounted `/preferences`; API + chat injection tests | Save/load prefs; appear in chat context; skipped in incognito |
| Auto model routing | Implemented, not verified | `model_router`, Chat Auto UI | Default requests omit forced model; fallback on provider failure |
| Auto capability selection | Verified (unit) | `capability_selection`, `composerIntent`, hotel/scholarship classification | Message selects web/research/analysis/Work; Chat\|Work bar for explicit mode |
| Work admission gate | Verified (unit) | Incomplete hotel/scholarship stays in chat; prompt injects essential fields only | Ask only missing essentials; never invent reservation |
| Web search + citations | Implemented, not verified | Tavily + source provenance; plus-menu Web search toggle | Real receipts only; no fabricated citations |
| Projects / Library | Implemented, not verified | Projects API + ArtifactWorkspace | CRUD, reopen artifacts across sessions |
| Customize (skills/connectors/agents) | Implemented, not verified | Primary sidebar Customize; Agents under Customize / More — not account | Only show live actions that work; Agents reachable from Customize |
| Falcon Work durable jobs | Verified (controlled) | Prior `test_work_core` + pickup/pause/worker **65 passed** | Create/run/pause/cancel/approve with real step evidence |
| Background worker/scheduler | Verified (controlled) | worker runtime + background pickup tests | Heartbeats fresh; queues drain without browser tab |
| Falcon Code shell | Verified (unit shell) | Brand switcher only (ChatGPT/Codex pattern); separate product, no module rail | Edit/propose/run with approvals; switcher retains context; honesty note for Monaco/LSP |
| Coding kernel v1 | Verified (controlled) | `test_work_kernel_v1.py` **36 passed** historically | Repair + pytest proof under configured backend |
| Finance module | Implemented, not verified | Own FinanceView + product rail; blocked live without Alpha Vantage key | Quotes/DCF/portfolio with freshness labels |
| News module | Blocked (config) | Own NewsView; empty RSS default | Connected feeds only; provenance timestamps |
| Maps module | Blocked (config / basemap) | Own MapsView; Mapbox token; geometry without claimed basemap | Search/route with honest disconnected basemap state |
| Billing / entitlements | Implemented, not verified | Stripe adapters; paid gates | Webhook-confirmed plan changes |
| Security boundaries | Implemented, not verified | Rate limit, ownership checks | Cross-user isolation |
| Frontend IA | Verified (unit) | Sidebar New/Projects/Library/Customize; Code via brand switcher; Work in composer Chat\|Work; slim account (settings/billing/workspace/help only); Claude-style plus | Greeting, brand switcher, working controls only |
| Production deploy (GCP/Compose/K8s) | In progress | Infra present; not exercised here | Health/ready, migrations, rollback documented |
| Hosted CI | Blocked | Workflow exists; not run on hosted repo | Green backend+frontend+browser+images for one commit |
| Real booking connectors | Blocked | No live booking provider credentials | Explicit approval + provider confirmation before claim |

## Highest-risk blockers (external)

1. Live model/search/Finance/News/Maps/Stripe credentials and quotas.
2. Production Postgres + Redis + object storage + TLS + monitoring.
3. Hosted CI never run on this checkout.
4. Real browser booking / multi-system Work journeys with receipts.
5. Sandboxed Falcon Code Docker acceptance (Monaco/LSP still not present).
6. Incomplete AgentTask → Work migration residual.

## Session verification log (this continuation)

| Check | Result |
|---|---|
| `pytest tests/test_chat_auto_work.py` | **12 passed** |
| Focused IA tests (productSwitcher, composerIntent, codeProductShell, productNavigation, surfacesPremium, chatRequestScope, imageGenerationWorkflow) | **passed** |
| `npm run build` | **passed** (tsc + vite) |
| Full frontend `npm test` | **383 passed**, fail 0 |
| Live Postgres / production deploy | Blocked |

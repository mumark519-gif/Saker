# Falcon platform — dependency map

Internal map of how the six products share infrastructure. Updated 2026-11-04.

```
                    ┌─────────────────────────────┐
                    │     ProductSwitcher (UI)      │
                    │ Falcon · Code · Work ·        │
                    │ Finance · News · Maps         │
                    └──────────────┬──────────────┘
           ┌───────────┬───────────┼───────────┬───────────┬──────────┐
           ▼           ▼           ▼           ▼           ▼          ▼
        ChatView   CodeView  WorkProduct  FinanceView  NewsView  MapsView
           │           │           │           │           │          │
           └─────┬─────┴─────┬─────┴─────┬─────┴─────┬─────┘          │
                 ▼           ▼           ▼           ▼                ▼
         chat_service   work_kernel  work_core  finance_work   news_service
         classify+route    _v1                   + data/*       maps_service
                 │           │           │
                 └─────┬─────┴─────┬─────┘
                       ▼           ▼
              capability_selection   connectors (GitHub live;
                       │              others catalog_only)
                       ▼
              agents / skills / tools
                       │
                       ▼
              scripts/worker.py ── process_next_work_run
                                 process_next_coding_run
                                 task_service.process_next (legacy)
              scripts/scheduler.py ── missions, news refresh, alerts
```

## Shared platform services

| Layer | Modules | Consumers |
|---|---|---|
| Auth / sessions / MFA | `app/auth`, `auth_service`, `security_service` | All products |
| Entitlements / billing | `enterprise/billing`, `api/billing` | Work, Code, connectors, agents |
| Kernel routing | `intelligence/classification`, `capability_selection`, `chat_service` | Falcon chat |
| Durable execution | `work_core`, `work_runner`, `work_lifecycle` | Work, Finance, Research, Maps investigate |
| Coding execution | `work_kernel_v1`, `code_workspace` | Falcon Code |
| Memory / files / RAG | `memory`, `document_service`, vector | Falcon, agents |
| Rate limit / audit | `rate_limit`, `AuditLogRecord` | API |

## External providers (credentials required)

| Provider | Env | Products | Live without key? |
|---|---|---|---|
| Model APIs | `OPENAI_*`, `ANTHROPIC_*`, `GOOGLE_API_KEY`, … | Falcon, Work synthesis | No (local Ollama optional) |
| Web search | `TAVILY_API_KEY` | Research | No |
| Finance | `ALPHA_VANTAGE_API_KEY`, `SEC_EDGAR_USER_AGENT` | Finance | No |
| News | `FALCON_NEWS_RSS_FEEDS_JSON` | News | Empty = disconnected (honest) |
| Maps | `FALCON_MAPBOX_ACCESS_TOKEN` | Maps | No |
| Booking | `FALCON_BOOKING_*` + licensed client | Work booking | Mock tests only; live scaffold blocked |
| GitHub connector | User PAT | Code/Work | Yes when connected |
| Stripe | `STRIPE_*` | Billing | Checkout disabled without keys |
| OAuth login | `GOOGLE_OAUTH_*`, `GITHUB_OAUTH_*` | Auth | Email/password always |

## Competing / legacy paths (do not expand)

| Path | Status |
|---|---|
| `task_service.enqueue` / worker `process_next` | Legacy AgentTask only; new admissions use `task_work` |
| `app/api/intelligence.py` | Parallel intelligence API — not the chat Kernel path |
| Catalog connector `install` | **Refused** for `catalog_only` (credentials not stored without a live path) |

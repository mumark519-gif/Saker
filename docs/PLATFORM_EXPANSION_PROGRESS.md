# Platform expansion — active implementation

The authoritative scope is the user's 67-section Falcon Platform Expansion
master prompt supplied on 2026-09-29. This work extends the existing product;
the older release matrix is evidence to investigate, not a completion claim.

## Requirement groups and acceptance evidence

| Requirements | Required end state | Current evidence / next verification |
| --- | --- | --- |
| 1, 32–34, 41–44, 47–48 | Shared execution authority, granular permission/risk contracts, context, citations, provenance and extension boundaries | Multiple tool contracts still exist (`agents/tool_registry.py`, `platform/tool_contracts.py`, canonical `tools/tool_registry.py`). Plugin tools now register in the canonical manager with account authorization at dispatch; broader registry convergence remains required. |
| 2–13, 19–20, 51–52 | Provider-backed Finance search, company pages, charting, statements, reproducible valuation, screeners, watchlists, portfolios and cited research | Finance implementation and regression suite exist. Re-audit UI→API→provider→persistent artifact/project paths and live-data configuration. |
| 14–20 | Sourced News feeds, clustering, summaries, timelines, follows and Finance entity links | News ingestion, revisions and alert tables exist; semantic clusters, shared entity identity and cited AI interoperability need verification/implementation. |
| 21–24 | Functional versioned Skills, installation/configuration, creation, permissions and use throughout Chat/Work/Agents/Projects/schedules | Current built-ins are metadata; execution calls the legacy response orchestrator. Durable installation, packages and canonical Work integration remain incomplete. |
| 25–31 | Secure extensible plugins and connectors, OAuth, credentials, scopes, configuration, discovery and real read/write actions | One reviewed Source Links plugin now has a durable account installation and shared tool execution; third-party plugin sandboxing remains missing. GitHub has persisted approved actions and encrypted PATs. Other listed connectors are catalog-only. OAuth login exists but is not Gmail/Drive connector authorization. |
| 35–40 | Configured agents, persistent project context, artifacts with lineage, shared scheduled execution, command palette and grouped universal search | Existing Work/Mission/project/artifact/scheduler implementations must be traced together; cross-product acceptance is unproven. |
| 45–50 | Notifications/discovery/developer contracts, enterprise policies and central entitlements | Existing auth/billing/admin foundations need extension-wide enforcement and UI verification. |
| 53 | Real geographic intelligence in shared workflows | Maps/Trip/layer implementations exist. Provider rights, configured live acceptance and cross-product context remain to verify. |
| 54–61 | No fake success, full layered features, migrations, observability, normalized errors, performance, mobile and consistent design | Must be checked per feature, including negative paths; a passing build cannot prove these requirements. |
| 62–67 | Repository audit, ordered incremental implementation, seven integration scenarios, complete delivery inventory and two broad workflow examples plus coding workflow | Active, incomplete. Keep all scenarios in scope; do not substitute local unit tests for live external acceptance. |

## Changes on 2026-09-29

- Skill API now passes the authenticated username as a separate service argument.
- Skill context is nested as user data and cannot replace top-level identity,
  registered skill ID, tool metadata or approval fields.
- Legacy response-only skill processing reports `response_generated` and an
  explicit execution flag. Error/unrecognized outcomes cannot claim completion;
  provider error details are not returned through the public error message.
- Added endpoint and service regression tests in
  `tests/test_skill_execution_boundary.py`: all five cases pass using
  `.venv/Scripts/python.exe -m pytest tests/test_skill_execution_boundary.py -q --disable-warnings`.
  These use an injected orchestrator and test the actual `/v1/skills` endpoint;
  they do not prove real skill tool execution or live provider acceptance.

## Pending acceptance scenarios from section 64

### Skill installation increment

- Added account-scoped `SkillInstallation` persistence and migration
  `0032_skill_installations` (after `0031_work_mission_webhook`).
- `PUT /v1/skills/{skill_id}/installation` enables/disables a built-in and records
  a versioned audit event. Catalog/detail APIs expose only the caller's state.
- The run endpoint rejects disabled/uninstalled skills. The Customize directory
  now saves this state, shows loading/errors, and disables Run until enabled.
- Existing built-ins are explicitly `response_only`; installing them does not
  grant tools or claim that their listed capabilities execute. Functional
  packages, shared runtime enforcement, Chat/Work/Agent discovery and project
  attachment remain required next work, not completed by this increment.
- Six regression cases pass, including enable/run/disable, fresh-request state,
  account isolation, audit events, identity integrity and unsuccessful outcomes.
  The combined suite including migration upgrade/downgrade/re-upgrade passed
  all seven cases using workspace-local test storage. TypeScript and production
  Vite build passed (59 modules); the sandboxed build initially failed on parent
  directory access, then the approved build succeeded. The migration has not
  been applied to a production database and browser interaction is unverified.

1. Apple search → real company data → contextual revenue analysis → report → project.
2. Company News → feed → Finance link → cited summary → related company News.
3. Gmail OAuth → encrypted connection → Chat search → Work draft → approved send → audit.
4. Skill enable → Chat/Work discovery → Agent use → permission enforcement.
5. Plugin installation → allowed registry → invocation → uninstall revocation.
6. Scheduled portfolio report → shared Work → Finance/News → artifact → notification.
7. Expired connector → explicit reconnect state → resumable task.

### Skills-to-Work handoff increment

- `POST /v1/skills/{skill_id}/work` creates a canonical pending Work job for an
  owned project and an enabled current-version skill. It uses `create_job` and
  commits the plan, skill-selection event, audit and checkpoint together.
- The Customize directory has a project selector, task-creation control and
  Open Work action. Creation is not shown as successful execution or proof.
- `tests/test_skill_work_handoff.py` verifies durable cross-route visibility,
  ownership, enablement/revocation, version lineage and absence of tool grants.
  Together with the boundary suite, seven cases pass; TypeScript passes.
- This is a handoff into the existing general Work engine, not a complete skill
  package runner. Skill-specific workflow/tool restrictions, runtime revocation,
  artifact schemas, validation and Chat/Agent/schedule integration remain open.

None of these is claimed complete by the skill boundary change. External
credentials, licensing and production deployment remain separate acceptance
gates; complete interfaces and provider-boundary tests while those are absent.

### Skill revocation at Work dispatch

- The general Work runtime rechecks its persisted `SKILL_SELECTED` records
  against the owner's current installation and catalog version before starting,
  resuming, and dispatching each step/batch. It refreshes installation state
  instead of trusting an already-loaded ORM object.
- Disabled, missing and version-mismatched skills stop a run with a durable
  authorization event and checkpoint. Repeated blocked checks do not duplicate
  the event; restoring the original version permits explicit recovery.
- Ten focused skill tests pass, including all three revocation cases and proof
  that no step executor is invoked while authorization is missing. This does
  not terminate an already in-flight external call or provide skill-specific
  tool sandboxing.

### Execution authorization regression verification (2026-09-30)

- The combined skill handoff, skill boundary, Work core and Work Mission suite
  passed all 47 cases (exit 0), using workspace-local pytest temporary storage.
  Coverage includes revocation between successive step dispatches, not just
  revocation before a job starts.
- The response-only skill Run endpoint now also rejects outdated installed
  versions before invoking the orchestrator, matching Work's version gate.
  The regression checks HTTP 403 and that the model-call count does not grow.
- These checks do not prove live external integrations or completion of the
  seven platform acceptance journeys. Functional skill packages and their
  Chat/Agent/schedule integration remain incomplete.

### Chat skill discovery

- Shared normal/streaming Chat preparation now includes server-owned discovery
  metadata for enabled, current-version skills belonging to the authenticated
  account. Incognito omits it. Discovery explicitly grants no tool permissions
  and preserves the response-only status of existing catalog entries.
- Added a discovery regression covering ownership, version mismatch and disable
  revocation. This is context discovery, not automatic skill execution; full
  functional packages and Agent/schedule integration remain required.
- Three discovery tests now pass, including direct execution of the shared
  Chat preparation path with normal/private modes and a forged client skill
  list. Provider generation is mocked at preparation; this proves context
  selection, not actual skill invocation or live-model behavior.

### Saved Agent skill discovery

- Saved Agent tasks use the shared owned/current-version skill discovery
  service at execution time. Client-supplied `available_skills` is replaced;
  the saved Agent tool allowlist remains unchanged. This supplies truthful
  response-only metadata, not skill package execution or new permissions.
- The Agent runtime regression now covers installation after enqueue and
  disablement before a subsequent queued run executes. Generation is mocked
  at the Agent executor boundary; live provider behavior remains unverified.

### Agent plan authorization enforcement

- The bounded Agent executor now preflights every planned tool against the
  configured allowlist before dispatching any step. Passing permissions to the
  planner alone was insufficient: a malformed plan could previously expand
  the available tools at the execution boundary.
- Three negative cases exercise unauthorized web search, terminal and connector
  send requests, including forged skill/approval context and an allowed first
  step. All assert zero tool calls. Together with Agent API/definition tests,
  all 11 cases pass. This guard does not itself implement connector execution
  or functional skill packages.

### Persisted Agent authorization errors

- Added a typed Agent plan-permission failure and a dedicated task-runtime
  handler. Unauthorized plans persist a failed status and failure event with
  a permissions-specific recovery message rather than a provider error.
- The API regression reloads the run from persistence and verifies status,
  error, failure event and absence of raw exception diagnostics. All seven
  Agent definition/authorization tests passed on a fresh run after the prior
  test-process handle became unavailable.

### Legacy Agent request identity boundary

- `/agents/run` and `/agents/prepare` now supply the authenticated account at
  the top level and nest client context under `user_context`, consistent with
  the Skill request boundary. User context remains available as task data but
  cannot replace top-level identity, approval or tool permission fields.
- Two real-route regressions inject forged identity/approval/tool fields and
  inspect the orchestrator boundary. Together with Agent routing and saved
  definition regressions, all 11 tests pass. The orchestrator is mocked in the
  new boundary tests; this does not prove model behavior or tool execution.

### Generic task dispatch boundary

- Public task creation rejects internal `agent_definition` and `workflow`
  fields. Specialized task snapshots must be constructed through their
  dedicated validated routes, not injected through generic user input.
- Generic queued execution supplies the persisted owner separately and nests
  user input, matching the direct Agent/Skill identity boundary.
- All 31 task-input, task-execution and saved-Agent regression cases passed.
  New tests verify rejected requests create no task and forged user context
  cannot replace the owner at the orchestrator boundary.

### Skills directory filtering

- Customize now supports case-insensitive name/description/category search,
  category selection and enabled-only filtering, with result count, reset and
  no-match messaging. Filters combine without changing saved installation state.
- Controls wrap on compact screens and use existing light/dark theme tokens.
  TypeScript and production bundling were checked; browser interaction and
  mobile visual acceptance remain unverified.

### First functional plugin lifecycle (2026-10-02)

- Removed the dead process-local plugin manager and its four empty-tool
  "Available" entries. The directory reads the authenticated `/plugins`
  catalog and shows only the reviewed Source Links plugin with publisher,
  version, risk, requested data access, install/uninstall and a working input.
- `0037_plugin_installations` persists account-scoped installed versions.
  Installation and removal are audited. The Source Links tool runs through
  `app.tools.tool_manager.execute_tool`; its executor rechecks installation
  at dispatch, including direct shared-tool calls, and records an invocation
  audit without saving supplied text. Uninstall revokes future invocations.
- Source Links extracts up to 50 HTTP(S) URLs from at most 10,000 characters;
  it makes no network request and cannot run third-party code. This is one
  functional built-in plugin, not a general third-party plugin marketplace,
  sandbox, organization policy, or Chat/Work/Agent plugin planner integration.
- Backend lifecycle and migration tests cover installation, invocation,
  account isolation, audit, uninstall and migration rollback. Frontend
  TypeScript and production Vite build passed. Live browser interaction and
  deployment migration remain unverified.

### Skills directory partial-failure loading (2026-10-02)

- Skill, connector and project requests settle independently. A connector
  outage no longer hides installed skills; a project failure disables Work
  handoff and shows a specific error. A fresh production frontend build passed
  after the previous approval-service interruption. Browser interaction is
  still unverified.

### Shared Finance–News company identity (2026-10-02)

- Migration `0038_company_news_entities` adds provider-verified company identities
  and persisted story mentions. News ingestion refreshes these links; verifying
  a company in Finance backfills matching existing stories. Matching is limited
  to cashtags and normalized whole company names, and is labeled a mention,
  not evidence that news caused a price movement.
- Finance adds company overview and related sourced-story routes. News feed,
  cluster, alert, and saved-story responses expose linked companies. The News
  UI links company mentions to Finance; Finance shows related News, with
  loading and provider-error states.
- Backend Finance/News regressions and the new cross-product/migration tests
  passed. Frontend TypeScript passed, but the production Vite build and local
  preview remain unverified: the sandboxed esbuild process cannot read the
  parent directory, and an approval-service usage limit blocked the approved
  build attempt. This is not a claim of a working deployed preview.
- Remaining limits include identity coverage beyond companies, more robust
  entity disambiguation at scale, price/event correlation, AI synthesis with
  source citations, and the broader cross-product workflow tests.
- Backfill candidate search now includes cashtags and the first significant
  provider-name token, so older stories using punctuation variants of a
  multiword name are not omitted before conservative full-name matching.
  Three targeted integration tests passed, including the new backfill case.
- News → Work investigation handoff now includes provider-verified Finance
  identity matches and explicitly warns that mentions do not establish market
  causation. The cross-product regression checks the persisted pending Work
  goal; 12 Finance–News/News API cases passed. This does not yet prove a
  completed AI investigation or generated cited artifact.
- News feed now returns bounded pages with `has_more`/`next_offset`; the UI can
  load older sourced stories without a bulk fetch, and avoids appending stale
  page results after filters change. TypeScript and 13 News/Finance–News cases
  passed. Offset pagination can shift if new stories arrive between requests;
  cursor pagination remains a production improvement.
- News now offers an on-demand AI excerpt brief through the existing model
  router and monthly usage gate. The response includes a direct publisher
  citation, scope/limitation statement, actual model identity, usage record,
  and audit event. Provider failure returns a safe unavailable state; a feed
  without an excerpt cannot be briefed. The UI shows the brief beside the
  story and links to the original source. TypeScript and 14 relevant backend
  cases passed with a mocked model boundary. This is not full-article
  verification, per-claim citation validation, or a finished Work report.

### Rebuilt production preview and local API routing (2026-10-02)

- The production frontend build completed successfully (TypeScript, 79 Vite
  modules). The built `dist/index.html` references the fresh bundles.
- Replaced the static-only local preview with `vite preview` on port 4174.
  Both development and preview proxy `/api` unchanged to the FastAPI backend,
  which already normalizes that prefix. This fixes the prior preview's 404
  on login-related API paths. The preview served the new bundle, the OAuth
  provider-status route returned 200 through the proxy, and protected News
  returned 401 without a token. Authenticated browser interaction, provider
  credentials, and full product acceptance are still unverified.

### Local PostgreSQL migration recovery (2026-10-03)

- Unified app and Alembic database URL normalization so plain PostgreSQL URLs
  use the installed psycopg 3 driver. The two URL regression cases passed.
- The local PostgreSQL database was stamped at `0003` while `0004`–`0007`
  tables already existed. A verified custom-format backup was made at
  `backups/falcon-pre-platform-migrations-20261003.dump` (ignored by Git).
  Live columns, nullability, indexes, unique constraints, and foreign keys for
  those tables were compared with a clean Alembic-built `0007` schema before
  stamping `0007`; the preexisting tables were not recreated.
- Revision `0009` now replaces only an exact known, empty prototype
  `agent_definitions` table. Unexpected shape or any rows fail closed. Isolated
  tests passed for both empty and populated cases. The local prototype table
  had zero rows and was replaced during the upgrade.
- The local database is now at `0038_company_news_entities` (head), with all
  64 model tables present. `/system/ready` through the production preview
  returns 200 with database and Redis healthy. The preview was reopened on
  port 4174. Authenticated browser workflows and provider-backed Finance/News
  behavior still require live acceptance testing.
- The combined clean-head, guarded legacy-table, and URL-normalization
  migration suite passed all five cases after the local upgrade.

### Schema-aware readiness (2026-10-04)

- `/system/ready` now compares the database's Alembic revision with the
  migration head bundled in the running code. Missing or stale schema returns
  503 with current/expected revision fields, rather than claiming readiness
  because `SELECT 1` works. Five production-boundary tests passed, including
  stale and current revision cases.
- A fresh in-process request against the local PostgreSQL database returned
  200 with `schema=current` at `0038_company_news_entities`. The already-running
  port-8000 process still emits the older readiness response and needs an
  operator-controlled restart before this guard is active there.

### News briefs → persistent Artifacts (2026-10-04)

- Successful excerpt briefs now create an owner-scoped report through the shared
  editable Artifact service. Version 1 preserves the generated text, publisher
  excerpt snapshot, source URL/publication time, story identity, model/provider,
  and explicit non-verification limitation. The News audit links the artifact;
  artifact creation and usage commit together. Failed provider calls create no
  artifact. No new database migration or separate storage system is needed.
- News exposes a Saved to Artifacts action. Existing artifact editing supports
  assigning the report to a Project. Regression coverage verifies retrieval,
  outsider denial, Project assignment/version increment, and failure behavior.
- All 14 News API/company integration tests passed in the project virtualenv;
  the frontend TypeScript/Vite production build passed. The initial system-Python
  run could not collect due to a missing Redis dependency; the configured project
  environment has it. Provider-backed browser acceptance remains unverified, and
  the running backend must load the updated code before this behavior is live.
- This is an attributed excerpt artifact, not an independently verified daily
  intelligence report. The full platform expansion remains incomplete.

### Shared content discovery (2026-10-04)

- Added authenticated `/search` and `/v1/search` backed by a shared read-only
  search service. Eleven groups cover owned chats, Projects, file names,
  editable Artifact titles, Agents and Work tasks, plus public Finance company
  identities, ingested News, Skills, Plugins and connector catalogs. Private
  queries apply the owner predicate before paging. Results omit file contents,
  artifact bodies, credentials and execution permissions.
- Queries are bounded to 200 characters, pages to 25 items per group, and
  offsets to 10,000. SQL LIKE metacharacters are escaped literally; ordering is
  deterministic. Catalog entries retain implementation/status metadata instead
  of being advertised as connected. Search itself grants no capabilities.
- The command palette now includes debounced grouped results, loading/error/
  empty states, retry and stale-response protection. Chat and Finance results
  open the selected conversation/company; other types truthfully open their
  owning area rather than pretending to select an individual record. The UI
  currently shows five per group; full item-specific navigation and group-page
  controls remain improvements. API paging is regression-tested.
- Two backend integration tests passed for authentication, owner isolation,
  omitted content, deterministic bounded paging, literal wildcard queries and
  connector status. Frontend production build passed. No migration is needed.
  Live backend reload/browser acceptance and indexed/full-text search at scale
  remain unverified; no remote connector content is searched by this endpoint.

### Real preview backend and search paging (2026-10-04)

- Runtime inspection identified port 8000 as `tests/finance_preview_server.py
  --proof-fixture`, not the configured PostgreSQL app. Earlier live readiness
  observations without schema fields therefore came from a disposable SQLite
  fixture, and must not be used as evidence of real PostgreSQL readiness. Its
  sole run was completed; no running/verifying/attempted run was present. The
  exact fixture listener was stopped; its isolated data files were preserved.
- Started the real app using the project virtualenv on localhost:8000. The
  existing 4174 preview proxies to it. Live readiness now reports schema=current,
  current/expected `0038_company_news_entities`, healthy database and Redis.
  OpenAPI includes both shared search paths and the News brief route. Search
  through the preview correctly returns 401 without authentication. These
  checks do not prove live provider responses or authenticated UI workflows.
  Disposable `finance-preview` credentials are not a real production account.
- Search supports a validated group selector, allowing individual bounded
  pages. The command palette has per-group Load more with deduplication, a
  concurrent-click lock, stale-response protection and recoverable errors.
  Other-type exact-record navigation remains incomplete.
- Both search integration tests and the production frontend build passed after
  the paging change. The real backend was reloaded; OpenAPI exposes the group
  parameter and readiness through 4174 still confirms the current schema.

### Company-aware shared Chat handoff (2026-10-04)

- Finance's provider-backed company panel offers Ask Falcon about this company.
  It opens the existing Chat composer with a visible removable symbol context.
  Only a validated identifier is sent; data and credentials resolve server-side.
- The existing context engine receives provider overview/statement citations,
  up to four annual and four quarterly reports per statement type, and up to
  five linked publisher excerpts. Timestamps, safe provider failure codes and
  explicit non-verification/no-live-quote limitations accompany the evidence.
- Explicit requests such as Build an investment memo can use the selected
  symbol to dispatch the existing Finance workflow. Unknown named targets and
  unsupported sending/trading/assumption instructions still require input.
  Normal and streaming tests generate actual workbook/memo files with Project
  association using the existing runtime and an isolated provider boundary.
- Both Chat APIs enforce ownership before message writes/provider calls. Tests
  cover grounding/citations, safe failure, outsider rejection, validation and
  incognito non-persistence. Sixteen initial Chat/context tests passed; after a
  parser edge-case repair, all 34 context/Finance-dispatch tests passed. The
  production frontend build passed. No database migration is needed.
- Selected company context is currently client-session state; cross-refresh
  restoration, claim-level citation validation, richer comparisons and live
  provider/browser acceptance remain incomplete. The full goal is not achieved.

### Durable conversation context (2026-10-04)

- Migration `0039_conversation_context` adds a JSON reference field to chats with
  an empty default for existing conversations. Context currently accepts only a
  validated Finance symbol; arbitrary instructions, approval flags and secrets
  are rejected by the owner-scoped GET/PUT `/chat/{id}/context` API (also under
  `/v1`). Changed references emit `chat.context_updated` audit records.
- Normal requests save explicitly selected symbols, restore omitted selections
  from their owned chat, and allow explicit removal. Private requests neither
  restore nor overwrite saved references. The composer restores context together
  with messages, suppresses stale responses, offers retry on restoration failure,
  and prevents sending/clearing while context operations are incomplete. Private
  mode does not fetch the saved context API.
- Eleven persistence/security/migration/Finance-handoff cases passed, including
  upgrade/downgrade with existing chat preservation. The final frontend production
  build passed. A verified PostgreSQL backup is retained at
  `backups/falcon-pre-context-20261004.dump`. Live Alembic upgrade preserved all
  655 existing chats, with zero null context values at revision 0039.
- This closes the previously noted selected-symbol durability gap. Full entity
  context, shared citation validation, provider-backed browser acceptance and the
  remaining platform specification are still incomplete.
- Fifteen additional Chat/contract/context regressions passed. The idle backend
  was reloaded; readiness through the preview now reports current/expected
  `0039_conversation_context`, and unauthenticated context access returns 401.
  Newly created conversations skip the initial history fetch so it cannot
  overwrite their first outgoing message during creation/streaming.

### News story context in shared Chat (2026-10-04)

- News cards now offer Discuss in Chat. The existing Chat composer carries a
  removable story reference, restores it when reopening the conversation, and
  resolves source-attributed headline/excerpt evidence through the shared Own
  Module/context engine. No separate News composer was introduced.
- Conversation context updates accept independently optional company/story
  references. All references are validated before mutation; missing stories
  return 404 without partially replacing company context. Owner checks and
  context-change auditing apply. Private requests neither restore nor persist
  saved references. Publisher evidence does not grant execution permissions.
- Reuses migration 0039's JSON context storage; no additional migration.
  Evidence is bounded to a 500-character headline and 2,000-character excerpt,
  carries publication/observation timestamps and source URL, and explicitly does
  not claim full-article verification or price causation.
- Thirteen focused News/Chat/company-context tests and fifteen News/entity/
  migration regressions passed. TypeScript and production build passed. The idle
  port-8000 backend was reloaded; preview readiness confirms PostgreSQL/Redis and
  current schema 0039, and live OpenAPI includes the story-reference contracts.
- Authenticated browser acceptance and real model citation accuracy remain
  unverified. Full article research, richer story/entity context, and the rest of
  the master platform specification remain incomplete.

### Structured News evidence in Work (2026-10-04)

- Investigate in Work no longer appends publisher prose to the planner's goal.
  It creates the same durable Work job with a source-context snapshot in its
  context step: headline, bounded excerpt, source URL, publication/observation
  timestamps, limitations, and verified Finance identities mentioned.
- The context executor produces a recorded observation for later specialist and
  Deliverable steps. Publisher revisions do not silently replace the admitted
  snapshot. Read-only search uses a bounded story-specific query; action scopes
  and other tools still use the user's objective, never that publisher query.
- Context snapshots have a 32KB admission limit and require a context-capable
  plan. CONTEXT_ATTACHED events record kinds/story reference without publisher
  prose. No additional database migration or execution permissions are needed.
- Eighteen News/entity/Chat tests passed before the final event addition. Sixteen
  final News/Work/entity tests passed; the broader Work-core run reached 100%
  without failures (its process handle is now gone). Coverage includes hostile
  publisher requests not expanding the plan into Gmail/GitHub actions, durable
  source snapshots, source-query isolation, and context observation persistence.
- This is not proof of a live independently verified News report. Search/model
  provider acceptance, claim-level citations, Chat-to-Work handoff, and the rest
  of the master platform specification still require implementation/verification.
- The prior backend and preview processes were later confirmed absent, so both
  local services were started again. Preview readiness reports database/Redis
  healthy at schema 0039. Both final hostile-publisher/query-isolation tests
  were rerun and passed. This runtime check is not authenticated provider or
  browser acceptance evidence.

### Durable Chat-to-Work handoff (2026-10-04)

- Chat composer's Work mode now admits a real pending Work job through
  POST /chat/{chat_id}/work (also under /v1), instead of using legacy Chat
  orchestration. A Project must be explicitly selected. Review run opens the
  exact persisted run using the work_run route parameter; navigation clears
  obsolete run parameters. Creation does not automatically authorize execution.
- The service verifies Chat and Project ownership before provider access,
  applies existing account/usage controls, and captures bounded recent history,
  selected company data and News source evidence using the shared resolvers.
  History/assistant statements remain context, not authorization or verified facts.
  Existing reference fields can be overridden or explicitly cleared for the run
  without changing saved conversation references.
- Admission, initial checkpoint and chat.work_created audit event commit together.
  Oversized evidence rolls back the job. Private and arbitrary permission-grant
  fields are rejected by the API; the composer explains that Work is persistent.
  Chat attachments must be placed in the chosen Project rather than claiming
  they were consumed by an unsupported Work attachment path.
- Submission is guarded against duplicate sends; stale handoff responses do not
  attach to another conversation. Project selection has loading/error/retry states.
  Work admission uses Saving Work task, not a streaming/Stop-generating indicator.
- Four handoff tests passed, including execution through the existing Work runner
  into a Project-owned editable report with source URL retained (model stubbed at
  its provider boundary). Eight initial handoff/context/security tests and eleven
  existing Finance/News Chat context regressions passed. Production builds passed.
- No new migration: source snapshots use WorkStep input/observations, audit and
  checkpoints already persisted by the platform. Live provider acceptance,
  authenticated browser/mobile checks, richer context and the full master
  specification remain incomplete.
- The verified idle backend was reloaded. Live OpenAPI exposes root and /v1
  Chat-to-Work routes; readiness through preview reports healthy PostgreSQL/Redis
  and current schema 0039. These are runtime contract checks, not live model or
  authenticated browser acceptance.
- All 203 frontend regression tests passed. Submission errors are also fenced
  against conversation changes, and context removal is disabled while a Work
  admission is pending.

### Reopenable conversation Work history (2026-10-04)

- GET /chat/{chat_id}/work (also /v1) discovers durable Work runs from the
  owner-scoped context-step link, independently of audit-log retention. Server
  pagination defaults to five, is capped at 25, and excludes full step payloads.
  Deleted or foreign conversations are not discoverable by another user.
- The Chat panel restores these links on reopening and offers exact-run review,
  bounded load-more, retry, and stale-response protection. Private mode neither
  loads nor displays persisted history. Status is the persisted API snapshot,
  not a fabricated execution or completion indicator. Mobile rows stack safely.
- Six handoff/history/account-limit tests passed; three new component interaction
  tests passed. The complete frontend suite passed 215 tests, and build passed.
  The source-context query also executed successfully against local PostgreSQL.
- Runtime checks exposed schema 0039 while code expected notification migration
  0040: development create_all had already created empty bootstrap tables with
  different defaults/timestamp definitions. Backup verified at
  backups/falcon-pre-notifications-20261004.dump (224966 bytes). Migration 0040
  now refuses populated/unfamiliar tables and only replaces recognized empty
  bootstrap tables through Alembic. No populated notification data is discarded.
- Authenticated browser/mobile and live model acceptance remain unverified; the
  full platform objective is not complete.
- Notification API/persistence/migration regressions passed five tests; bootstrap
  guards passed three cases (empty known schema, populated refusal, unfamiliar
  refusal). PostgreSQL guards take an exclusive lock before checking emptiness
  so concurrent inserts cannot be discarded by the repair.
- After backup verification and a zero-active-execution check, live Alembic
  upgrade 0039 to 0040 succeeded. Only the two empty known bootstrap tables were
  recreated; no populated notification records were removed. All 655 existing
  chats were preserved. Preview readiness now reports current/expected 0040,
  database and Redis healthy. The retained backup can recover the pre-migration
  state if needed; no restore was performed.

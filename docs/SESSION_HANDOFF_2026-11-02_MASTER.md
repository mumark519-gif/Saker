# Falcon AI handoff — IA completion (2026-11-02 night)

## Baseline

- Working tree: `D:\Falcon-AI` (no git remote in this checkout).
- Public launch target **31 Oct 2026 is past**. Status remains: active release-candidate work, not production-approved.
- Architecture: FastAPI monolith (`app/`) + React/Vite hash SPA; Work worker/scheduler; Finance/News/Maps modules; skills/connectors/agents registries.

## IA now in force

| Surface | Where it lives |
|---|---|
| Falcon AI ↔ Falcon Code | Brand switcher (Codex-style), not account, not primary nav |
| Chat \| Work | Composer mode switch in the message bar; auto Work when the message is an outcome |
| Finance / News / Maps / Work | Separate product views + module rail (Chat/Work/Finance/News/Maps) |
| Agents / Skills / Connectors | Customize (+ More → Build & connect) |
| Account popover | Settings, Plans & billing, Profile & workspace, Help, theme, sign out — slimmed |

## What already works (evidence-backed)

- Chat streaming, prefs/custom instructions, auto Work routing for clear actions, missing-info gate for incomplete hotel/scholarship requests.
- Durable Work core + coding kernel v1 (prior controlled suites).
- Separate Falcon AI / Falcon Code shells; Codex-style brand switcher both directions.
- Finance/News/Maps UIs with honest disconnected states when keys/feeds missing.
- GitHub connector `live_pat`; other connectors catalog-only.
- Frontend suite green after this pass; `npm run build` green; `pytest tests/test_chat_auto_work.py` **12 passed**.

## Completed in this continuation

1. Composer **Chat \| Work** mode + Claude-style plus (files, project, web, research, skills/connectors, image).
2. Account stripped of Agents / Co-work / Code.
3. Falcon Code is brand-switcher-only (removed from More and from Code’s product rail).
4. Product rail is Falcon AI modules only: Chat, Work, Finance, News, Maps.
5. Account popover and Claude plus CSS tightened (less oversized chrome).
6. Completion matrix updated to match.

## Immediate next executable tasks

1. Configure News RSS + Mapbox + Finance keys; run live module smoke (`scripts/local_e2e.py` pattern).
2. Finish AgentTask → Work migration residuals if any open API paths remain.
3. Falcon Code: evaluate Monaco/LSP only if schedule allows; otherwise keep reviewed textarea + kernel path honest.
4. Real booking connector only when a licensed provider + credentials exist — do not simulate.
5. Hosted CI on a frozen commit; production Postgres/Redis/TLS rehearsal.

## Do not claim

- Live hotel booking, scholarship submission, Shopify/Vercel OAuth, Maps basemap tiles, or production deploy succeeded without provider evidence.

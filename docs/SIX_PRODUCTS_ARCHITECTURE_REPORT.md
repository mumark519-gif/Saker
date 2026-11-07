# Falcon — Six Independent Products Architecture

Implementation report (2026-11-04).

## 1. Architecture and navigation changes

Falcon is now six independently shelled products. The **logo / product name control** is the only canonical product switcher.

| Product | Entry | Shell |
|---|---|---|
| Falcon | `#/` / chat | Shared Falcon sidebar (New, Projects, Library, Customize, chats) |
| Falcon Code | `#/code` | Dedicated Code shell (no Falcon AI sidebar) |
| Falcon Work | `#/work` (+ missions/runs/…) | Dedicated Work shell with Work nav |
| Falcon Finance | `#/finance` | Dedicated Finance page + product switcher |
| Falcon News | `#/news` | Dedicated News page + product switcher |
| Falcon Maps | `#/maps` | Dedicated Maps page + product switcher |

**Removed duplicate entry points**
- Chat \| Work composer toggle
- ProductRail module bar (Chat/Work/Finance/News/Maps)
- Finance / News / Maps shortcuts from the Chat ⋯ menu and empty-state home actions
- Product launchers from Falcon AI “More” (Explore / Work groups)
- Floating Code-only mini switcher (“← Falcon AI”) in favor of the shared six-product menu

**Preserved**
- Hash routes, browser history, leave guards, Work/Finance deep links
- Shared auth, billing, kernel, agents/skills/connectors, memory, files, projects
- Automatic chat→Work admission via message intent (`inferComposerPlan`), without a mode toggle
- Background Work/Finance jobs are not started or cancelled by product switches

## 2. Files created, modified, removed

**Created**
- `frontend/src/lib/products.ts` — six-product catalog + standalone/Work surface helpers
- `frontend/src/components/ProductSwitcher.tsx` — shared logo switcher
- `frontend/src/components/WorkProductView.tsx` — Falcon Work product shell
- `frontend/tests/sixProductsArchitecture.test.mjs`
- `docs/SIX_PRODUCTS_ARCHITECTURE_REPORT.md`

**Modified (selected)**
- `frontend/src/app/App.tsx` — standalone product routing; Work shell; hide Falcon sidebar on product shells
- `frontend/src/components/Sidebar.tsx` — uses `ProductSwitcher`
- `frontend/src/components/CodeView.tsx` — six-product switcher
- `frontend/src/components/ChatView.tsx` — removed toggle, rail, product shortcuts; ⋯ = conversation/account
- `frontend/src/components/FinanceView.tsx` / `NewsView.tsx` / `MapsView.tsx` — product switcher; no ProductRail
- `frontend/src/components/ProductView.tsx` — no longer hosts Work product or ProductRail
- `frontend/src/lib/productNavigation.ts` — platform-only More groups
- Styles in `complete-ui.css`
- Tests: `productSwitcher`, `exploreQuickLinks`, `productNavigation`, `codeProductShell`, `imageGenerationWorkflow`, `sidebarRename`

**Removed**
- `frontend/src/components/ProductRail.tsx`

## 3. Routes for all six products

| Product | Route | Notes |
|---|---|---|
| Falcon | `` (empty hash) / default | Conversations |
| Falcon Code | `#/code` | Coding workspace |
| Falcon Work | `#/work` | Overview; also `#/missions`, `#/runs`, `#/live-view`, `#/decisions`, `#/proof`, `#/routines` |
| Falcon Finance | `#/finance` | Optional `?finance_run=` deep link |
| Falcon News | `#/news` | |
| Falcon Maps | `#/maps` | |

Platform surfaces (`#/settings`, `#/projects`, `#/billing`, …) remain available from Falcon More / account / product action buttons and restore the Falcon sidebar when selected.

## 4. Shared vs product-specific services

**Shared (unchanged backend)**
- Auth, sessions, entitlements, billing
- Falcon Kernel / model routing
- Agents, skills, connectors, memory, knowledge, files, projects
- Work execution engine, Finance/News/Maps APIs

**Product-specific UI**
- Falcon: `ChatView` + Sidebar
- Code: `CodeView` + `CodeWorkspace`
- Work: `WorkProductView` + `WorkView`
- Finance / News / Maps: existing dedicated views with independent chrome

## 5. Tests executed and results

| Suite | Result |
|---|---|
| Product architecture frontend set (switcher, navigation, Code shell, six-products, composer intent, surface routes, sidebar rename, image workflow, code bridge) | **32 passed** |
| `npx tsc --noEmit` | **passed** |
| `pytest tests/test_work_v1_1_acceptance.py tests/test_chat_auto_work.py` | **22 passed** |
| `npm run build` | **passed** (includes deferred `WorkProductView` chunk) |

## 6. Remaining incomplete features / blockers

1. **Code** still notes missing Monaco/LSP (pre-existing honesty note).
2. **Maps** still does not claim interactive basemap tiles (pre-existing).
3. **News / Finance** remain provider-credential dependent for live data.
4. Visual screenshot capture of a live authenticated session was not attached; evidence is structural (aria-labels, dedicated shells, tests). Operators can verify each product via the logo switcher in a running app.
5. Cross-product deep links (e.g. News → Work, Maps → Work) still navigate into Work without cancelling jobs — intentional.

## 7. Evidence of each product interface

| Product | Evidence |
|---|---|
| Falcon | Chat column + Sidebar; product switcher lists “Falcon”; no ProductRail / Chat\|Work toggle (`sixProductsArchitecture`, `exploreQuickLinks` tests) |
| Falcon Code | `aria-label="Falcon Code product"`; dedicated shell; six-item switcher (`codeProductShell` test) |
| Falcon Work | `WorkProductView` with `aria-label="Falcon Work product"`, Work nav, hero; App routes Work surfaces here |
| Falcon Finance | Finance page topbar uses `ProductSwitcher`; ProductRail removed |
| Falcon News | `aria-label="Falcon News product"` + product switcher |
| Falcon Maps | `aria-label="Falcon Maps product"` + product switcher |

Verification checklist from the assignment:
- [x] No Chat/Work toggle
- [x] No product shortcuts in Chat ⋯
- [x] No duplicate ProductRail / Explore product launchers
- [x] Each product opens its own shell
- [x] Backend capabilities retained
- [x] Switching products does not own job lifecycle (navigation only)

# Falcon AI tests/e2e

Chat cases serve a private per-module snapshot of the completed production build,
so a concurrent Vite build cannot replace or temporarily delete the assets under
test. A missing build still skips explicitly; a failed/incomplete snapshot is not
a passing test. History and stream source receipts are checked through the real
API client and rendered disclosure, including keyboard operation, retrieval
timestamps, safe source links and no raw protocol markers in the answer. Expanded
source and conversation screenshots are retained in ignored test directories.

`test_chat_scrolling.py` runs the built React application in Chromium at desktop (1280×900), laptop (1024×768), tablet (768×1024), and mobile (390×844) sizes. A local controlled HTTP fixture supplies history and paced streaming text; external network requests are blocked. It verifies reader-position retention, accessible latest-message recovery, subsequent stream following, and horizontal overflow. It also checks the compact active composer, editable follow-up draft, available stop control, rejection of overlapping submissions, and retained draft when the multiline idle composer returns. A second journey checks that persisted background Work observations refresh while Chat stays usable and a follow-up draft survives completion. Both journeys use the rendered navigation affordance, not an assumed device breakpoint. Screenshots go into the test run's ignored temporary directory.

```powershell
cd frontend
npm.cmd run build
cd ..
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q tests/e2e/test_chat_scrolling.py
```

Missing build/browser dependencies are explicit skips, not completion. This is UI integration evidence with controlled data, not proof of live authentication, provider output, durable cloud execution, or the full critical-user-journey matrix.

CI runs these tests in a separate `browser-e2e` job after the frontend job produces the build artifact. That job installs Chromium and its OS dependencies, checks the build/browser paths, runs all `tests/e2e` cases and rejects a zero-test or skipped-test report. The backend CI job excludes this separately covered directory and retains its own JUnit/progress journal. Passing component tests alone does not satisfy the browser job. Workflow source validation is not evidence that a hosted CI run has passed.

`test_connector_browser.py` exercises the built GitHub connector UI at desktop and mobile sizes. A controlled local HTTP fixture returns history unavailability, a pending exact-action approval, a connection-binding failure that persists across reload, and a failed then successful disconnect. The test checks visible recovery, disabled stale controls, no approval before the explicit click, no repeated approval after failure/reload, return to the unverified configuration form, and horizontal overflow. External requests are blocked. This is not live GitHub execution, OAuth acceptance, production authentication, or evidence that catalog-only connectors work.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/e2e/test_connector_browser.py
```

`test_code_workspace.py` exercises the built managed Code workspace at the same four viewport sizes: open/edit source, submit a revision-bound proposal, review its diff, retain a draft when cancelling discard, explicitly discard before acceptance, refresh the revision, send a quoted path as one command argument, show stdout and stderr together with truncation warnings, and reject malformed quotes without another request. It checks horizontal overflow and saves an ignored temporary screenshot. The HTTP fixture supplies all results and blocks external requests; this does **not** run a real command, validate paid authorization, create a GitHub PR, or prove the complete Code agent workflow.

The Code journey also verifies explicit no-match search results, truncated-result disclosure, source snapshot revision and returning to the file tree when the query is cleared. Focused frontend regressions additionally cover pending/failed search, retry, stale snapshot warnings and immediate invalidation when the query changes.

Direct `#/code` entry uses the dedicated Falcon Code shell without the main Falcon sidebar. The journey checks that Return to Falcon respects unsaved source confirmation and restores the Chat sidebar after a clean return. A separate signed-out browser context must see the shared sign-in screen rather than a Code editor. This tests UI session gating only; real API authorization and paid entitlement enforcement require their independent backend/production checks.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/e2e/test_code_product_browser.py
```

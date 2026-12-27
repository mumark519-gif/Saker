# Saker for Chrome

A Manifest V3 extension that puts Saker in Chrome's side panel, like Claude in Chrome. People ask Saker to do things on the page they're on (shared with one checkbox) or across the web, watch each step, stop it, and read the answer. Tasks started in the Saker app can use the same Chrome too.

- Pairing: Saker → Settings → Saker for Chrome → **Get a code**, then type it in the side panel.
- Side panel (`panel.html`): the toolbar button or Alt+Shift+S opens it. `POST /api/v1/chrome/tasks` starts a task (with the shared tab), `GET /api/v1/chrome/tasks/{id}` shows progress and the answer, `POST …/stop` stops it. Shared tabs join the green "Saker" group.
- The extension long-polls `GET /api/v1/chrome/next` (header `X-Saker-Chrome: <device token>`) and posts results to `/api/v1/chrome/result`. No websockets or Redis needed.
- It only touches tabs it opened (kept in a green "Saker" tab group). Saker asks the person before each new website in a task, never types passwords or card numbers, and asks before sending, posting, buying or deleting.
- Server: `app/services/chrome_link.py`, `app/api/chrome.py`. Agent tool: `my_chrome` (steps: tabs, open, read, click, type, scroll, screenshot, back, close, console).

## What's in 1.6

- **Your OK before it counts**: a click, Enter or Delete that sends, posts, buys, books, deletes or submits something waits
  for the person's approval. The extension looks at the real element (`describeTarget` in `page.js`, `commitLabel` in
  `tools.js`; the `check` step) and looks again right before acting, also inside a batch. Search boxes, cookie notices and
  plain links don't ask.
- **Embedded parts from other websites** (booking calendars, forms, payment boxes, cookie notices) are read and used like
  the rest of the page. Each is read inside its own frame (`embedded` in `page.js`, `readPage` in `background.js`) and its
  refs start at 1001, 2001, … (`numberFrames` in `tools.js`). Adverts and tiny frames are left out.
- Signing out turns this Chrome's key off at Saker too (`POST /api/v1/chrome/unlink`).
- PDFs, Chrome pages and pages that didn't load say so instead of failing the step.
- Clicks near the bottom of a page no longer hit Saker's own bar; shared tabs stay in their window; a task started while
  notifications are being checked is no longer forgotten. Needs Chrome 120.

## What's in 1.5

A redesigned side panel. The page Saker can use sits inside the message box, and **+** holds shortcuts and "Record a
workflow". How Saker works, the model and the tabs are menus that explain each choice (models on a bigger plan show a lock).
Approvals, questions and failures share one calm card, failures have **Try again**, files a task made are listed, and
signing out asks first.

## What's in 1.2 (like Claude in Chrome)

- **Which tabs**: This tab, All tabs in this window (up to 12, sent as `tabs`), or No tab.
- **How Saker works**: Act, Plan first (shows a plan once, then works on its own) or Ask first (`mode`: act / plan / ask).
- **Model picker**: the same choices as Saker's message bar (`GET /api/v1/chrome/models`).
- **Shortcuts**: save a prompt (or a finished task) and use it with `/`. Kept in `chrome.storage.local`.
- **Schedules**: run a shortcut every day, on weekdays or weekly at a time (`chrome.alarms`, `schedule.js`); runs while Chrome is open.
- **Record a workflow**: press record, do the steps in the page, stop: the steps become a shortcut Saker can repeat
  (`recorder` in `page.js`). Passwords and card numbers are never recorded.
- **Notifications** when a task needs your OK, has a question, finishes or fails (can be turned off in the menu).
- **Right-click**: "Ask Saker about this page" and "Ask Saker about \"selection\"".
- **Console** step for developers: errors, warnings and failed requests in Saker's tabs.

`npm test` runs the schedule tests.

## Build and publish

`npm run zip` (or the "Chrome extension" GitHub workflow) makes `saker-chrome.zip`. Upload it at
https://chrome.google.com/webstore/devconsole (one-time $5 developer registration). The store listing needs:
- a privacy policy URL (https://saker.llc/privacy),
- a justification for `<all_urls>` ("Saker opens and reads the websites a task needs, only in tabs it opened, with the person's approval per site"),
- a justification for `sidePanel` ("Saker's chat lives in the side panel"), `notifications` ("tells you when a task needs
  you or is done"), `contextMenus` ("Ask Saker about this page") and `alarms` ("runs your scheduled shortcuts"),
- screenshots (1280×800).

To try it locally: chrome://extensions → Developer mode → Load unpacked → this folder.

# Saker for Chrome

A Manifest V3 extension that puts Saker in Chrome's side panel, like Claude in Chrome. People ask Saker to do things on the page they're on (shared with one checkbox) or across the web, watch each step, stop it, and read the answer. Tasks started in the Saker app can use the same Chrome too.

- Pairing: Saker → Settings → Saker for Chrome → **Get a code**, then type it in the side panel.
- Side panel (`panel.html`): the toolbar button or Alt+Shift+S opens it. `POST /api/v1/chrome/tasks` starts a task (with the shared tab), `GET /api/v1/chrome/tasks/{id}` shows progress and the answer, `POST …/stop` stops it. Shared tabs join the green "Saker" group.
- The extension long-polls `GET /api/v1/chrome/next` (header `X-Saker-Chrome: <device token>`) and posts results to `/api/v1/chrome/result`. No websockets or Redis needed.
- It only touches tabs it opened (kept in a green "Saker" tab group). Saker asks the person before each new website in a task, never types passwords or card numbers, and asks before sending, posting, buying or deleting.
- Server: `app/services/chrome_link.py`, `app/api/chrome.py`. Agent tool: `my_chrome`.

## Build and publish

`npm run zip` (or the "Chrome extension" GitHub workflow) makes `saker-chrome.zip`. Upload it at
https://chrome.google.com/webstore/devconsole (one-time $5 developer registration). The store listing needs:
- a privacy policy URL (https://saker.llc/privacy),
- a justification for `<all_urls>` ("Saker opens and reads the websites a task needs, only in tabs it opened, with the person's approval per site"),
- a justification for `sidePanel` ("Saker's chat lives in the side panel"),
- screenshots (1280×800).

To try it locally: chrome://extensions → Developer mode → Load unpacked → this folder.

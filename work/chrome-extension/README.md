# Saker for Chrome

A Manifest V3 extension that lets Saker Work use the person's own Chrome (signed in to their accounts), like Claude in Chrome.

- Pairing: Saker → Settings → Saker for Chrome → **Get a code**, then type it in the extension's popup.
- The extension long-polls `GET /api/v1/chrome/next` (header `X-Saker-Chrome: <device token>`) and posts results to `/api/v1/chrome/result`. No websockets or Redis needed.
- It only touches tabs it opened (kept in a green "Saker" tab group). Saker asks the person before each new website in a task, never types passwords or card numbers, and asks before sending, posting, buying or deleting.
- Server: `app/services/chrome_link.py`, `app/api/chrome.py`. Agent tool: `my_chrome`.

## Build and publish

`npm run zip` (or the "Chrome extension" GitHub workflow) makes `saker-chrome.zip`. Upload it at
https://chrome.google.com/webstore/devconsole (one-time $5 developer registration). The store listing needs:
- a privacy policy URL (https://saker.llc/privacy),
- a justification for `<all_urls>` ("Saker opens and reads the websites a task needs, only in tabs it opened, with the person's approval per site"),
- screenshots (1280×800).

To try it locally: chrome://extensions → Developer mode → Load unpacked → this folder.

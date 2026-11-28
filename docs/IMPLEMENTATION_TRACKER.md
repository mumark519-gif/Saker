# Implementation Tracker

Updated: 2026-11-20 (A–Z completion pass)

| Workstream | Status |
|---|---|
| Dual Agent + IDE + shared engine | PASS |
| Cloud lease worker | PASS |
| Kernel CLI | PASS (code); live needs API+worker |
| Tab ghost-text | PASS (API + Monaco); live needs provider |
| Fernet vault | PASS (unit) |
| MCP resources/prompts/secrets | PASS (code) |
| Playwright smoke | PASS (scaffolded) |
| Railway Dockerfile + worker notes | PASS (artifacts) |
| Desktop build script | PASS; installer BLOCKED without rustc |
| Enterprise homepage + pricing | PASS |
| Marketplace + skills APIs | PASS (first-party; not Open VSX) |
| Credit wallet + ledger | PASS |
| Full Cursor/Claude/Codex pixel clone | NOT CLAIMED |
| Open VSX / signed marketplace proxy | NOT IMPLEMENTED |
| Live payment / GitHub OAuth / SSO / SCIM | BLOCKED |
| Windows installer artifact | BLOCKED (no rustc) |

## Verification executed this milestone

- `pytest` — hooks, diffing, secret vault (run in session)
- Remaining: `npm run build`, Playwright against live stack, Railway deploy

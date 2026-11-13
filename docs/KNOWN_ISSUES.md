# Kernel AI — Known Issues

## Blockers

1. **Docker engine** often unavailable locally → sandbox fail-closed; no real terminal/tests in agent.
2. **AI provider API keys** unset → agent model calls fail with honest provider errors (no fake completions).
3. **GitHub OAuth credentials** unset → connect/import fail-closed.
4. **Billing provider** unset → checkout refuses simulated success.
5. **Railway / public HTTPS** not deployed yet.
6. **Cloud autonomy E2E (A/B/E)** requires hosted worker + Postgres + keys; local architecture is lease-based but not production-hosted.
7. **Rust toolchain missing** → Tauri Windows installer cannot be built on this machine yet (`rustc` not on PATH).
8. **Vercel** — project not linked (run `vercel link` before `/status`).

## Product gaps (honest non-parity)

- No language servers / IntelliSense beyond Monaco syntax highlighting
- No VS Code marketplace
- No interactive PTY / multi-terminal split
- No debugger breakpoints UI
- IDE splitters are still coarse (toggle/minmax oriented; free-drag polish incomplete)
- Multi-tenant isolated sandbox fleet not provisioned (single Docker sandbox design only)
- Artifact storage is local filesystem, not S3-compatible object storage

## Recent fixes

- Agent tasks no longer run inline on the HTTP request; they enqueue for cloud workers.
- Worker leases, heartbeats, pause/resume, and stale lease recovery added.

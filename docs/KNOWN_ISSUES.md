# Kernel AI — Known Issues

## Cleared on this machine

- Docker Desktop engine is running
- `kernel-sandbox:local` built and executing commands
- Postgres + Redis via `infra/docker/docker-compose.yml`
- AI provider keys present — live stream tests passed (OpenAI/Anthropic/xAI/Google)

## Still blocked

1. **GitHub OAuth** (`GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`) unset → connect/import/push live blocked
2. **Stripe** unset / `BILLING_PROVIDER=none` → checkout remains fail-closed (honest)
3. **Rust toolchain** missing → Kernel Desktop / ConPTY binary not built here
4. **Language servers / debugpy on PATH** may still be incomplete for IDE LSP/DAP live checks

## Product gaps (not Cursor parity)

- Node DAP adapter not bundled
- Tab ghost-text autocomplete product
- Railway public deploy
- Pixel Cursor UI clone not claimed (Kernel design; Cursor-class features)

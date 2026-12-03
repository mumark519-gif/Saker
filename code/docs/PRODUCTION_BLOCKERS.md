# Saker Code — Production Blockers

## External blockers

- AI provider API keys.
- GitHub OAuth app credentials.
- Paddle seller verification, price IDs, default payment link, and webhook secret.
- SMTP credentials and verified sender/domain.
- PostgreSQL production host and credentials.
- Redis production host if Redis-backed features are enabled.
- Cloud hosting accounts and a production domain.
- Rust toolchain for desktop builds.
- Apple Developer account, signing identity, and notarization credentials.
- Windows signing certificate.
- Linux signing/repository infrastructure.
- Desktop update endpoint and signing key.

## Repository blockers

- Speculative model names must be verified against provider APIs.
- Email verification/reset pages do not exist.
- SSO and SCIM are missing.
- Paddle subscription lifecycle is implemented and tested with signed sample events; test end to end in the Paddle sandbox before launch.
- Browser automation is missing.
- Dedicated agent memory is missing.
- Open VSX and extension signing are missing.
- Auto-updater is missing.
- macOS/Linux installer artifacts are not produced or verified.
- Live Postgres migration and hosted worker are not verified.
- Docker sandbox is not live-verified.
- Live provider execution is not verified.
- Live GitHub OAuth/import/push/PR is not verified.
- Live desktop PTY and Rust builds are not verified.
- Backups, disaster recovery, and external monitoring are not implemented.

## Critical security blockers

- APP_SECRET_KEY must not remain at its development fallback.
- Fernet encryption is derived from APP_SECRET_KEY and is not KMS-managed.
- MCP: stdio servers are off in production unless an operator allowlists exact commands (`MCP_STDIO_MODE`, `MCP_STDIO_ALLOWLIST`); they run with a clean environment, a temp directory, CPU/file limits and a real timeout, but still share the API host. Remote servers are checked against private networks before each session (DNS can still change between the check and the connection). Remote servers can use a key in a header or OAuth sign-in (`services/mcp_oauth.py`: discovery, dynamic client registration, PKCE, resource indicators, refresh); the sign-in callback is `API_BASE_URL/api/mcp/oauth/callback`, so `API_BASE_URL` must be the public address. Services without dynamic registration need the user to create an app with that callback and paste its client ID.
- Sandbox network/host isolation must be proven, not assumed.
- OAuth state and session tokens need production storage/revocation review.
- Organization authorization must be applied consistently.
- Desktop update packages require signature verification.

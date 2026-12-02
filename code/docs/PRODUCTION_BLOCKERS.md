# Saker Code — Production Blockers

## External blockers

- AI provider API keys.
- GitHub OAuth app credentials.
- Stripe merchant credentials, price IDs, and webhook signing secret.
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
- Complete Stripe subscription lifecycle is missing.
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
- MCP stdio servers execute configured processes server-side and require allowlisting/policy controls.
- Sandbox network/host isolation must be proven, not assumed.
- OAuth state and session tokens need production storage/revocation review.
- Organization authorization must be applied consistently.
- Desktop update packages require signature verification.

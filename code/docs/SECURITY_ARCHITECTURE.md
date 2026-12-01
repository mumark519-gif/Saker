# Security Architecture

**Updated:** 2026-11-15

## Controls in place

- Password hashing + httpOnly session cookies
- CSRF on mutating routes
- Workspace path confinement for project files
- Sandbox fail-closed for terminal (approval for dangerous commands)
- Provider / GitHub tokens server-side only
- Agent mode tool ACL (ask/plan/review cannot write or run terminal)
- MCP probe never fabricates live connectivity
- Checkout fail-closed without billing provider

## Remaining

- Full multi-tenant sandbox fleet
- Prompt-injection hardening beyond rules
- Alembic migrations for new tables on Postgres
- Signed desktop credential store

See also `docs/SECURITY.md` and `docs/SECURITY_AND_QUALITY.md`.

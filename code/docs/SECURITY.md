# Saker Code — Security

## Principles

1. Never store plaintext passwords.
2. Never commit `.env`, tokens, credentials, or private keys.
3. Never expose GitHub or AI provider secrets to the browser.
4. Never execute untrusted user/agent code on the API host.
5. Treat repositories and tool outputs as untrusted input.

## Authentication

- Registration / login / logout
- Password hashing via passlib bcrypt
- Server-side session tokens stored hashed
- Email verification and password reset endpoints (tokenized; email delivery requires SMTP config)
- CSRF protection for cookie-authenticated mutating requests

## Authorization

- All project/file/agent/billing routes require authenticated user
- Resource ownership checks on every project-scoped operation
- Plan entitlements enforced before expensive AI/agent operations

## Sandbox

- Docker-isolated workspace mounts
- Resource and time limits
- Command allowlist / approval for dangerous operations
- Filesystem jail under `data/workspaces/<project_id>`
- Network restricted by default
- Fail closed if Docker unavailable (documented production blocker)

## Headers and hardening

- Security headers middleware
- Input validation with Pydantic
- Rate limiting on auth and AI endpoints
- Structured audit logging for auth, agent tools, sandbox, billing

## Secret management

- Environment variables via `.env` locally and Railway secrets in production
- `.env.example` documents required keys without values
- `.gitignore` excludes `.env`, workspace data secrets, and key material

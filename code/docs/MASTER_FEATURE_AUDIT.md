# Kernel AI — Master Feature Audit

**Audit date:** 2026-11-24
**Method:** Source review, existing report comparison, web build/unit run, backend full-suite run, and local infrastructure checks.
**Status values:** VERIFIED · IMPLEMENTED · PARTIAL · PLACEHOLDER · BLOCKED · MISSING

## Evidence summary

- Web build: passed.
- Web unit tests: 1 passed.
- Backend full suite: 62 passed, 4 skipped.
- Live Docker tests: 2 passed after Docker engine/sandbox image verification.
- Rust desktop toolchain: installed and verified.
- Local database: SQLite development fallback was used; production Postgres was not verified.
- Live providers, GitHub OAuth, Stripe, SMTP, and hosted services: not configured or live-tested.

## Core platform

| Feature | Status | Evidence |
|---|---|---|
| Registration/login/logout | VERIFIED | [auth.py](/D:/KERNEL%20AI/apps/api/app/routers/auth.py), auth tests |
| httpOnly sessions/CSRF | VERIFIED | [deps.py](/D:/KERNEL%20AI/apps/api/app/deps.py), security tests |
| Password recovery backend | IMPLEMENTED | [auth.py](/D:/KERNEL%20AI/apps/api/app/routers/auth.py); no reset UI route found |
| Email verification backend | IMPLEMENTED | [auth.py](/D:/KERNEL%20AI/apps/api/app/routers/auth.py), [email.py](/D:/KERNEL%20AI/apps/api/app/services/email.py); no verification UI route found |
| Projects and file operations | VERIFIED | projects/files tests |
| Persistent conversations/messages | IMPLEMENTED | SQLAlchemy models and AI routes; no live Postgres verification |
| User preferences | IMPLEMENTED | preferences route/model |
| Notifications | PARTIAL | Preferences exist; SMTP hooks exist but desktop/email delivery surfaces are incomplete |
| Activity/history | IMPLEMENTED | conversation history and agent events |
| Organization creation/member management | IMPLEMENTED | [organizations.py](/D:/KERNEL%20AI/apps/api/app/routers/organizations.py); migration/model not live-Postgres tested |
| Role-based organization permissions | PARTIAL | owner/admin/member checks exist; project/team scoping and invite lifecycle are incomplete |
| Background worker | IMPLEMENTED | [worker.py](/D:/KERNEL%20AI/apps/worker/worker.py); live always-on worker not verified |

## AI infrastructure

| Feature | Status | Evidence |
|---|---|---|
| OpenAI adapter | IMPLEMENTED | HTTP chat/streaming implementation |
| Anthropic adapter | IMPLEMENTED | HTTP chat/streaming implementation |
| Google Gemini adapter | IMPLEMENTED | HTTP generate/stream implementation |
| xAI adapter | IMPLEMENTED | OpenAI-compatible chat/stream implementation |
| Live provider execution | BLOCKED | No provider credentials and no live smoke test |
| Provider fallback | IMPLEMENTED | Adapter fallback loop; live behavior unverified |
| Tool calling | IMPLEMENTED | Provider tool payload parsing plus engine execution |
| Streaming | IMPLEMENTED | Provider stream implementations and SSE chat route |
| Token accounting | IMPLEMENTED | UsageEvent and credit debit code |
| Credit accounting | VERIFIED | Unit/integration credit tests |
| Rate limits | PARTIAL | Plan limits and checks exist; distributed/Redis enforcement is not demonstrated |
| Model catalog | PARTIAL | [registry.py](/D:/KERNEL%20AI/apps/api/app/ai/registry.py) includes provider/catalog entries with apparently speculative names such as GPT-6 and Claude 5.5/Fable; live availability must be corrected against provider APIs |
| Secure key management | PARTIAL | Server environment + Fernet for stored secrets; no KMS/Vault and APP_SECRET_KEY fallback remains |

## Autonomous agents

| Feature | Status | Evidence |
|---|---|---|
| Shared engine | VERIFIED | [engine.py](/D:/KERNEL%20AI/apps/api/app/agent/engine.py) and unit tests |
| Planning/task decomposition | IMPLEMENTED | Plan mode and todo tool |
| Tool execution | VERIFIED | agent tools tests |
| File editing/diffs/checkpoints | VERIFIED | edit/diff/checkpoint tests |
| Terminal execution | BLOCKED | Docker fail-closes locally without Docker |
| Progress/events/SSE | IMPLEMENTED | AgentEvent and SSE route |
| Cancellation/pause/resume | IMPLEMENTED | Queue/API tests |
| Lease recovery | VERIFIED | Cloud queue tests |
| Worker heartbeat | PARTIAL | Heartbeat exists between iterations, but provider calls may run beyond the lease without a background heartbeat |
| Browser automation | MISSING | No browser tool/session implementation found |
| Persistent memory | MISSING | Conversation history/rules/skills exist; no dedicated memory store, recall, or summarization lifecycle |

## IDE

| Feature | Status | Evidence |
|---|---|---|
| Monaco editor | IMPLEMENTED | Desktop-gated IDE workspace |
| Desktop-only entry | IMPLEMENTED | [IdeDesktopGate.tsx](/D:/KERNEL%20AI/apps/web/src/pages/IdeDesktopGate.tsx) |
| Nested file tree/editor/save | IMPLEMENTED | IDE source and file API tests |
| LSP completion/hover/definition/references/rename/format | IMPLEMENTED | [lspBridge.ts](/D:/KERNEL%20AI/apps/web/src/ide/lspBridge.ts); live language-server round-trip not verified |
| Document outline | IMPLEMENTED | Document-symbol provider added; live server result not verified |
| Diagnostics | IMPLEMENTED | publishDiagnostics Monaco integration |
| Inline autocomplete | IMPLEMENTED | Monaco inline provider; live provider call unverified |
| Native desktop ConPTY | IMPLEMENTED | [pty.rs](/D:/KERNEL%20AI/apps/desktop/src-tauri/src/pty.rs); Windows Tauri build passed |
| Web/local PTY fallback | IMPLEMENTED | [pty_sessions.py](/D:/KERNEL%20AI/apps/api/app/services/pty_sessions.py); live shell/resize verification missing |
| Python DAP | IMPLEMENTED | debugpy process implementation; live DAP session not verified |
| Node DAP | PARTIAL | Backend accepts configurable command, but UI still disables node and no adapter package/config is bundled |
| Breakpoints/variables UI | PARTIAL | Breakpoint and log plumbing exists; variable/scopes/stack behavior is not end-to-end verified |
| Git status/diff/log/commit/push | IMPLEMENTED | Git routes; GitHub Data API commit/push needs live credentials |
| Local/cloud environment switch | PARTIAL | Environment labels exist; production consistency is incomplete |
| Open VSX | MISSING | No Open VSX client, catalog, download, or verification |
| Extension signing | MISSING | No signature verification, trust policy, or signed package format |
| First-party marketplace | IMPLEMENTED | local first-party catalog and install side effects |

## Desktop

| Feature | Status | Evidence |
|---|---|---|
| Tauri 2 integration | VERIFIED | Tauri source/config and Windows x64 NSIS/MSI build passed |
| Desktop local workspace I/O | VERIFIED | Rust commands compiled in Windows Tauri build |
| Windows x64 | VERIFIED UNSIGNED | NSIS/MSI artifacts built and SHA-256 checksums published |
| Windows ARM64 | BLOCKED | Rust ARM64 target and signing/install verification unavailable |
| macOS DMG | BLOCKED | macOS signing/notarization CI not credentials-verified |
| Linux DEB/RPM/AppImage | BLOCKED | CI scaffold exists; external packages and live artifacts unverified |
| Code signing | BLOCKED | No certificates |
| Auto-update | MISSING | No signed updater endpoint or Tauri updater configuration |
| Installer checksums | MISSING | Download page is fail-closed but no release pipeline verifies/publishes checksums |
| Desktop notifications | PARTIAL | Plugin dependency/config exists; no delivery e2e |

## Enterprise

| Feature | Status | Evidence |
|---|---|---|
| Organizations/seats | IMPLEMENTED | API/model/migration/settings UI exist; migration live-Postgres test missing |
| Team admin UI | IMPLEMENTED | Settings team section; invite/member management is basic |
| RBAC | PARTIAL | owner/admin/member server checks exist, but not applied consistently across all project/resources |
| Spend controls | PARTIAL | credit limits/pooled credit fields exist; no enforced pooled organizational debit |
| Audit logs | IMPLEMENTED | audit model/export route |
| Audit export | IMPLEMENTED | CSV route |
| SSO | MISSING | SSO settings are readiness text only |
| SCIM | MISSING | No SCIM provisioning endpoints |
| Signed extensions | MISSING | No signature verification |

## Billing

| Feature | Status | Evidence |
|---|---|---|
| Free/Pro/Max/Ultra/Team/Enterprise catalog | IMPLEMENTED | plan service and pricing UI |
| Stripe checkout | IMPLEMENTED | provider code; no live credentials/checkout test |
| Stripe webhook | IMPLEMENTED | signature verification code; no live webhook test |
| Subscription creation | PARTIAL | checkout completion applies plan; customer ID mapping is incomplete |
| Failed payments/cancellation/refund | MISSING | No complete invoice/refund/cancel/downgrade lifecycle |
| Usage metering | IMPLEMENTED | UsageEvent and credit ledger |
| Credit deductions | VERIFIED | idempotency tests |
| Production Stripe | BLOCKED | merchant credentials and price IDs |

## Infrastructure and release

| Feature | Status | Evidence |
|---|---|---|
| PostgreSQL support | IMPLEMENTED | SQLAlchemy and migrations; fallback to SQLite in development |
| Redis support | PARTIAL | configured/readiness probe; queue/worker uses Postgres, no Redis-backed cache/rate limiting found |
| Railway API config | IMPLEMENTED | Docker/Railway files |
| Production deploy | BLOCKED | no project/domain/credentials |
| Worker deployment | IMPLEMENTED | separate worker command documented; no hosted deployment |
| HTTPS | BLOCKED | depends on hosting/domain |
| database migration | PARTIAL | migrations exist; target Postgres migration run not verified |
| backups/recovery | MISSING | no backup/restore automation or runbook evidence |
| logging | IMPLEMENTED | structured request logging |
| monitoring/uptime alerts | PLACEHOLDER | readiness endpoint/status page exist; no external monitoring |
| CI | IMPLEMENTED | web/API CI workflow |
| desktop release CI | PARTIAL | workflow exists; signing/updater/checksum publication unverified |

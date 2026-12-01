# Kernel AI — Release Readiness

## Release gates

Kernel AI is not release-ready until all P0 and P1 launch gates pass.

### Core web/API

- [ ] Production PostgreSQL migration passes.
- [ ] Production settings reject SQLite fallback.
- [ ] Registration/login/verification/reset E2E passes.
- [ ] CSRF/session/cookie security passes.
- [ ] Cross-project and cross-user authorization passes.
- [ ] Status and readiness endpoints are tested.

### AI/agents

- [ ] At least one provider passes live chat and streaming smoke tests.
- [ ] Tool calling passes a real edit/test task.
- [ ] Agent approval, cancellation, pause, resume, timeout, retry, and lease recovery pass.
- [ ] Credit debits are idempotent and no task executes without entitlement.
- [ ] No fake model or success claims remain.

### IDE

- [ ] Desktop-only gate is enforced.
- [ ] Native workspace open/edit/save passes.
- [ ] LSP completion, hover, definition, references, rename, formatting, diagnostics, and outline pass.
- [ ] PTY open/input/resize/close passes.
- [ ] Python DAP passes launch/stop/breakpoint/stack/scopes/variables.
- [ ] Git status/diff/log/commit/push passes with credentials.

### Sandbox

- [ ] Sandbox image builds.
- [ ] Docker network isolation passes.
- [ ] Memory/CPU/PID limits pass.
- [ ] Workspace mount and host escape tests pass.
- [ ] Timeout/cancellation passes.
- [ ] Fleet sandbox cleanup passes.

### GitHub

- [ ] OAuth connect and token storage pass.
- [ ] Import, branches, commit/push, and PR pass.
- [ ] Webhook signature verification passes.

### Billing

- [ ] Stripe checkout passes test mode.
- [ ] Webhook signature and replay handling pass.
- [ ] Subscription activation, failure, cancellation, refund, upgrade, and downgrade pass.
- [ ] Credit and plan synchronization pass.

### Desktop

- [ ] Windows x64 installer builds and upgrades.
- [ ] Windows ARM64 builds if supported.
- [ ] macOS DMG builds, signs, notarizes, and opens.
- [ ] Linux DEB/RPM/AppImage build and launch.
- [ ] Checksums and signatures publish.
- [ ] Updater downloads/verifies/releases only signed artifacts.

### Operations

- [ ] Production deploy passes.
- [ ] Worker deploy passes.
- [ ] Database backup and restore pass.
- [ ] Monitoring, logs, and alerts pass.
- [ ] Incident/recovery runbook exists.
- [ ] Secrets are outside source control.

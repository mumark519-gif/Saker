# Security & Quality

## Controls in place

- bcrypt passwords, httpOnly sessions, CSRF on mutating routes
- Server-side entitlement + credit checks
- Path traversal guards on workspace files
- Docker sandbox fail-closed
- Secrets only in env / encrypted columns
- Desktop Tauri: capability allowlists; no arbitrary shell from untrusted UI strings

## Quality gates

- pytest API suite
- vitest component smoke
- `npm run build` for web
- Tauri build when Rust toolchain present (otherwise BLOCKED)

## Honest non-claims

No SOC2/ISO claims. No signed installers until certificates exist.

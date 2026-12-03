# Saker Code — Known Issues

## Cleared on this machine (when deps present)

- Docker sandbox / Postgres / Redis when compose is up
- Fernet vault unit tests
- Hunk keep/reject unit path

## Still blocked

1. **GitHub OAuth** (`GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`) unset → connect/import/push live blocked
2. **Paddle** unset / `BILLING_PROVIDER=none` → checkout remains fail-closed (honest)
3. **Rust toolchain** missing → Saker Code desktop installer not built here
4. **Language servers / debugpy on PATH** may still be incomplete for IDE LSP/DAP live checks
5. **Railway project** not created from this session → no production URL claimed

## Product gaps (honest)

- Open VSX / signed marketplace proxy
- Live SSO / SCIM
- Node DAP adapter not bundled
- Pixel Cursor UI clone not claimed (Saker design; Cursor-class features)
- Code signing + auto-update need certificates / update endpoint

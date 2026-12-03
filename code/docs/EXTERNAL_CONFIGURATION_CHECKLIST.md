# Saker Code — External Configuration Checklist

Never send credentials in chat or commit them to the repository.

## AI providers

- [ ] OPENAI_API_KEY
- [ ] ANTHROPIC_API_KEY
- [ ] GOOGLE_API_KEY
- [ ] XAI_API_KEY
- [ ] Verify model IDs exist for the account.
- [ ] Run live chat, stream, tools, timeout, and fallback smoke tests.

## GitHub

- [ ] GITHUB_CLIENT_ID
- [ ] GITHUB_CLIENT_SECRET
- [ ] GITHUB_REDIRECT_URI
- [ ] GITHUB_WEBHOOK_SECRET
- [ ] Register OAuth callback URLs.
- [ ] Test connect, import, branch, commit, push, and PR creation.

## Paddle

- [ ] BILLING_PROVIDER=paddle
- [ ] PADDLE_API_KEY, PADDLE_CLIENT_TOKEN
- [ ] PADDLE_WEBHOOK_SECRET
- [ ] PADDLE_PRICE_* (monthly and yearly for Key, Pro, Max, Team)
- [ ] Default payment link `/checkout` and webhook URL.
- [ ] Test checkout, renewal, failure, cancellation, downgrade, refund, and invoice paths.

## SMTP

- [ ] SMTP_HOST
- [ ] SMTP_PORT
- [ ] SMTP_USER
- [ ] SMTP_PASSWORD
- [ ] SMTP_FROM
- [ ] Add verification/reset/security email templates.
- [ ] Add delivery-failure logging and operator alerts.

## Hosting

- [ ] APP_ENV=production
- [ ] APP_BASE_URL
- [ ] API_BASE_URL
- [ ] CORS_ORIGINS
- [ ] COOKIE_SECURE=true
- [ ] Production APP_SECRET_KEY
- [ ] PostgreSQL DATABASE_URL
- [ ] Redis REDIS_URL
- [ ] PostgreSQL SSL configuration
- [ ] HTTPS/custom domain
- [ ] API, worker, and web deployment services
- [ ] Scheduled migration and worker health checks

## Desktop

- [ ] Rust toolchain and target installations.
- [ ] Windows x64 signing certificate.
- [ ] Windows ARM64 signing certificate if publishing ARM64.
- [ ] Apple Developer account.
- [ ] macOS signing identity.
- [ ] Apple notarization credentials.
- [ ] Linux signing/repository credentials if required.
- [ ] Tauri updater public key.
- [ ] Private updater signing key stored only in CI secrets.
- [ ] Update manifest endpoint and CDN.
- [ ] Release artifact checksums.

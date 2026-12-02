# Saker Work container stack

`Dockerfile` builds the shared API/worker/scheduler image. `Dockerfile.frontend`
builds the locked Vite bundle and serves it from an unprivileged Nginx runtime
on port 8080. The frontend proxies same-origin `/api/` traffic to `falcon-api`,
supports SPA route fallback, and applies the browser Content-Security-Policy.

Before `docker compose up --build`, set `POSTGRES_PASSWORD`, a production-strength
`SECRET_KEY`, and the exact HTTPS `CORS_ORIGINS`. The stack intentionally refuses
an implicit development origin. Compose exposes the frontend at port 8080 and
the API at port 8000 for operator diagnostics; a production edge must terminate
TLS in front of the frontend, add HSTS there, and avoid publicly exposing the
diagnostic API port.

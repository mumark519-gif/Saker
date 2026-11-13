# Operations

Services: `web` (Vite/static), `api` (uvicorn), `worker` (poll loop), Postgres, optional Redis.

Health: `GET /health`, `GET /ready`.

Worker env: `KERNEL_WORKER_ID`, same `DATABASE_URL` as API.

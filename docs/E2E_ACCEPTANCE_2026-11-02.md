# Falcon local end-to-end acceptance — 2026-11-02

## Verdict

**Local authenticated product slice passed.** This is not a production launch certificate.

Stack used:

- API `http://127.0.0.1:8000` + durable worker
- Frontend `http://127.0.0.1:5173` (Vite proxy `/api` → API)
- SQLite smoke DB `.test-tmp/falcon-e2e.db` (configured PostgreSQL in `.env` was unreachable)

Command:

```powershell
$env:PYTHONPATH="."; $env:DATABASE_URL="sqlite:///./.test-tmp/falcon-e2e.db"
python -m scripts.local_e2e --base-url http://127.0.0.1:8000
```

## Results

| Step | Result |
|---|---|
| health / ready / providers | PASS |
| register / login | PASS |
| preferences read/write | PASS |
| maps status (`configured=false`) | PASS (honest) |
| news sources (`configured=false`) | PASS (honest) |
| connectors (GitHub `live_pat`, 7 catalog-only) | PASS |
| chat pipeline | PASS — **live Gemini** answer (OpenAI was rate-limited earlier; failover used Gemini) |
| paid grant + project | PASS |
| Work create → queue → worker complete + proof | PASS |
| Code workspace metadata | PASS |

Exit: `E2E_SLICE_PASSED` / `E2E_EXIT=0`

## Release archive

- `releases/falcon-ai-e2e-20261102-162434.zip` (889 files, SHA-256 manifest, source-only)

## Still not production-complete

- Hosted CI not run
- PostgreSQL in this machine’s `.env` unreachable (use SQLite override or fix DB)
- News/Maps/Finance live data need operator keys/feeds
- Booking and most OAuth connectors remain catalog-only
- Stripe live billing not exercised
- Docker Code sandbox not exercised
- Full backend/browser suites not re-run as one aggregate in this slice

# Billing Architecture

Provider-agnostic interface (`BILLING_PROVIDER=none|stripe|paddle|…`).

Checkout and webhooks verify server-side. Frontend never marks payment success alone.

Plans and credit rates live in `app/services/plans.py` (DB-backed admin later).

Credit wallet: `credit_wallets` + `credit_transactions` ledger.

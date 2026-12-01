# Payment Provider Setup

1. Confirm merchant eligibility for the operating jurisdiction (Pakistan entity constraints apply).
2. Set `BILLING_PROVIDER` and provider secrets in Railway/env — never commit them.
3. Configure webhook endpoint `/api/billing/webhook` with signature verification.
4. Map provider price IDs to Kernel plan codes in env (`STRIPE_PRICE_PRO`, etc.).
5. Run a test-mode checkout end-to-end before enabling live mode.

Until configured, checkout returns an explicit configuration error (fail-closed).

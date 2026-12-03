# Payment provider setup

Saker sells plans through **Paddle** (merchant of record). One price for every country.

1. Create a Paddle account and finish seller verification. Use **Sandbox** first (`PADDLE_ENVIRONMENT=sandbox`).
2. Catalog → Products: create Key, Pro, Max and Team, each with a monthly and a yearly price (Key $9 / $90, Pro $20 / $200, Max $100 / $1,000, Team $40 / $400 per seat). One price for every country. Put the `pri_...` IDs in `PADDLE_PRICE_KEY`, `PADDLE_PRICE_KEY_YEARLY`, `PADDLE_PRICE_PRO`, and so on.
3. Checkout → Checkout settings: set the **default payment link** to `https://<SAKER_CODE_DOMAIN>/checkout` and approve that domain. That page opens Paddle's checkout.
4. Developer tools → Authentication: create an API key (`PADDLE_API_KEY`) and a client-side token (`PADDLE_CLIENT_TOKEN`).
5. Developer tools → Notifications: add `https://<SAKER_CODE_DOMAIN>/api/billing/webhook` for the `subscription.*` and `transaction.completed` events. Put its secret key in `PADDLE_WEBHOOK_SECRET`.
6. Set `CODE_BILLING_PROVIDER=paddle` and restart. Buy a plan with a Paddle test card, then switch to live values.

"Manage billing" in Saker opens Paddle's customer portal (change card, invoices, cancel). Cancelling keeps the plan until the paid period ends.

Code: `apps/api/app/services/payments.py` (checkout, plan change, cancel, portal, signed webhooks), `apps/api/app/routers/billing.py`, web page `src/pages/marketing/CheckoutPage.tsx`. Tests: `tests/test_paddle_billing.py`.

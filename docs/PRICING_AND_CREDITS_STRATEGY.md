# Pricing & Credits Strategy

## Proposed tiers (configurable in backend — not hard-coded in UI)

| Plan | Monthly credits (proposal) | Concurrent agents | Notes |
|---|---|---|---|
| Free | 50_000 | 1 | Try Kernel |
| Pro | 500_000 | 3 | Individual developers |
| Max | 2_000_000 | 8 | Intensive agent use |
| Team | per-seat Pro-class | pooled | Admin + shared projects (roadmap) |
| Enterprise | custom | custom | Contact sales |

Prices are **backend-configured**. Displayed amounts come from `/api/billing/plans`. Payment capture remains fail-closed until a merchant provider is approved for the operating entity.

## Credits

- Immutable ledger (`credit_transactions`)
- Model-aware rates (tokens × rate_micros)
- Agent tasks record usage events + credit debits after real provider/tool results
- No debit on button click alone
- Idempotency keys on deductions

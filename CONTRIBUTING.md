# Contributing

## Workflow

1. Branch from `main`. Never commit directly to `main`.
2. Keep each change to one product where possible; CI runs only for the product folder you change.
3. Open a pull request. CI must pass before merging.

## Before you push

```bash
make test        # both products
make lint        # Saker Work lint
```

## Conventions

- Product names come from `work/frontend/src/work/brand.ts` and `code/apps/web/src/brand.ts`. Don't hard-code them elsewhere.
- User-facing text is plain, specific and in sentence case. No internal terms (for example "lease", "fail-closed") in the interface.
- Never commit `.env` files, databases, build output or installers. Releases are built and signed by CI.
- Database changes always come with an Alembic migration.

"""Like Claude's top tier, Fable runs on extra usage only: it never uses the plan's limits."""
import pytest

FABLE = "anthropic:claude-fable-5-2"


def test_fable_needs_extra_usage_and_spends_only_that():
    from app.ai.registry import list_models
    from app.db import SessionLocal
    from app.models import User
    from app.services import credits, usage_limits

    with SessionLocal() as db:
        user = User(email="fable@example.com", password_hash="x", name="F", email_verified=True, plan="max")
        db.add(user)
        db.commit()
        wallet = credits.ensure_wallet(db, user)
        wallet.balance = 0
        db.commit()
        with pytest.raises(PermissionError, match="extra usage"):
            credits.require_usage(db, user, FABLE)
        credits.require_usage(db, user, "openai:gpt-6.2-sol")  # other models use the plan as usual

        wallet.balance = 50_000
        db.commit()
        credits.require_usage(db, user, FABLE)
        before = usage_limits.status(db, user)
        row = usage_limits.record(db, user, 20_000, kind="usage", idempotency_key="fable-1", extra_only=True)
        after = usage_limits.status(db, user)
        assert row.meta["extra"] == 20_000 and row.amount == 0
        assert credits.ensure_wallet(db, user).balance == 30_000
        before.pop("extra_credits"), after.pop("extra_credits")
        assert after == before  # the 5-hour and weekly limits didn't move

    rows = {m["id"]: m for m in list_models()}
    assert rows[FABLE]["extra_only"] is True
    assert rows["openai:gpt-6.2-sol"]["usage"] == 1.0
    assert rows["openai:gpt-6.2-astra"]["usage"] > 1

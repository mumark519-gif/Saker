"""Like Claude's top tier, Fable runs on extra usage only: it never uses the plan's limits."""
import pytest

FABLE = "anthropic:claude-fable-5-2"


def test_fable_needs_extra_usage_and_spends_only_that():
    from app.ai.registry import list_models
    from app.db import SessionLocal
    from app.models import User
    from app.services import credits, usage_limits

    with SessionLocal() as db:
        user = User(email="fable@example.com", password_hash="x", name="F", email_verified=True, plan="pro")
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

    rows = {m["id"]: m for m in list_models("pro")}
    assert rows[FABLE]["extra_only"] is True
    assert {m["id"]: m for m in list_models("max")}[FABLE]["extra_only"] is False
    assert rows["openai:gpt-6.2-sol"]["usage"] == 1.0
    assert rows["openai:gpt-6.2-astra"]["usage"] > 1


def test_more_effort_gives_the_model_a_bigger_budget():
    import asyncio

    from app.ai import adapters

    async def budget(effort):
        adapters.set_effort(effort)
        return adapters.OUTPUT_TOKENS.get()

    assert asyncio.run(budget("low")) == 2048
    assert asyncio.run(budget("medium")) is None  # each provider's normal budget
    assert asyncio.run(budget("max")) > asyncio.run(budget("high")) > 4096
    assert asyncio.run(budget("nonsense")) is None


def test_chat_accepts_only_known_effort_levels():
    from pydantic import ValidationError

    from app.schemas import ChatRequest

    assert ChatRequest(message="hi", effort="high").effort == "high"
    with pytest.raises(ValidationError):
        ChatRequest(message="hi", effort="ultra")


def test_max_and_ultra_include_fable_in_their_limits():
    from app.db import SessionLocal
    from app.models import User
    from app.services import credits, usage_limits

    with SessionLocal() as db:
        user = User(email="fable-max@example.com", password_hash="x", name="M", email_verified=True, plan="ultra")
        db.add(user)
        db.commit()
        credits.ensure_wallet(db, user).balance = 0
        db.commit()
        credits.require_usage(db, user, FABLE)  # no extra usage needed
        row = credits.debit_usage(db, user, model_id=FABLE, tokens_in=1000, tokens_out=1000, idempotency_key="fable-ultra")
        assert row.amount < 0 and not row.meta.get("extra_only")
        assert usage_limits.status(db, user)["session"]["used"] > 0

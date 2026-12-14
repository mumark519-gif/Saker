"""Claude Fable and GPT Astra are on Max and above only; other plans see them locked."""
import pytest

FABLE = "anthropic:claude-fable-5-2"
ASTRA = "openai:gpt-6.3-astra"


def test_max_only_models_are_locked_below_max():
    from app.ai.registry import list_models
    from app.db import SessionLocal
    from app.models import User
    from app.services import credits

    with SessionLocal() as db:
        user = User(email="fable@example.com", password_hash="x", name="F", email_verified=True, plan="pro")
        db.add(user)
        db.commit()
        credits.ensure_wallet(db, user).balance = 500_000  # extra usage doesn't unlock them
        db.commit()
        for model in (FABLE, ASTRA, "openai:gpt-6.2-astra"):  # the old Astra id is the same model
            with pytest.raises(PermissionError, match="Max plan"):
                credits.require_usage(db, user, model)
        credits.require_usage(db, user, "openai:gpt-6.2-sol")  # Sol stays on Pro
        credits.require_usage(db, user, "anthropic:claude-opus-5-5")

    pro = {m["id"]: m for m in list_models("pro")}
    assert pro[FABLE]["plan_locked"] is True and pro[ASTRA]["plan_locked"] is True
    assert pro["openai:gpt-6.2-sol"]["plan_locked"] is False
    for plan in ("max", "ultra", "enterprise"):
        rows = {m["id"]: m for m in list_models(plan)}
        assert rows[FABLE]["plan_locked"] is False and rows[ASTRA]["plan_locked"] is False
    assert pro["openai:gpt-6.2-sol"]["usage"] == 1.0
    assert pro[ASTRA]["usage"] > 1


def test_auto_and_stand_ins_never_pick_a_max_only_model(monkeypatch):
    from app.ai import registry

    monkeypatch.setattr(registry, "provider_configured", lambda provider: True)
    registry._down.clear()
    for task in ("routine", "agent", "difficult"):
        assert registry.route_model_id(task) not in {FABLE, ASTRA}
    assert registry.default_model_id() not in {FABLE, ASTRA}
    for model in ("anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5-5", "openai:gpt-6.2-sol"):
        assert not {FABLE, ASTRA} & set(registry.fallback_model_ids(model))
    assert registry.resolve_model_id("openai:gpt-6.2-astra") == ASTRA
    # With no provider set up (or only Anthropic), Auto and the default still aren't Max-only.
    monkeypatch.setattr(registry, "provider_configured", lambda provider: False)
    assert registry.default_model_id() not in {FABLE, ASTRA}
    assert registry.resolve_model_id("auto") not in {FABLE, ASTRA}
    monkeypatch.setattr(registry, "provider_configured", lambda provider: provider == "anthropic")
    assert registry.resolve_model_id("auto") not in {FABLE, ASTRA}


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

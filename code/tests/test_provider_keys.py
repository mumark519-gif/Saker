"""Bring your own provider key: stored encrypted, never returned, used first, and not charged credits."""
import app.db as db_mod
from app.ai.registry import bind_user_keys, provider_configured, provider_key, using_user_key
from app.models import User, UserProviderKey
from app.services.credits import debit_usage, ensure_wallet

KEY = "sk-ant-api03-" + "x" * 40 + "WXYZ"


def test_add_list_and_remove_a_key_without_exposing_it(auth_client):
    saved = auth_client.put("/api/provider-keys/anthropic", json={"key": KEY})
    assert saved.status_code == 200, saved.text
    body = saved.text
    assert KEY not in body and "WXYZ" in body
    row = next(k for k in saved.json()["keys"] if k["provider"] == "anthropic")
    assert row["connected"] is True and row["last4"] == "WXYZ"
    with db_mod.SessionLocal() as db:
        stored = db.query(UserProviderKey).one()
        assert KEY not in stored.key_encrypted
    gone = auth_client.delete("/api/provider-keys/anthropic").json()["keys"]
    assert not next(k for k in gone if k["provider"] == "anthropic")["connected"]


def test_rejects_unknown_providers_and_malformed_keys(auth_client):
    assert auth_client.put("/api/provider-keys/acme", json={"key": KEY}).status_code == 422
    assert auth_client.put("/api/provider-keys/openai", json={"key": "short"}).status_code == 422
    assert auth_client.put("/api/provider-keys/openai", json={"key": "sk-" + "a" * 30 + " b"}).status_code == 422
    # A saved key makes that provider's models available to this user.
    assert auth_client.put("/api/provider-keys/grok", json={"key": "xai-" + "q" * 40}).status_code == 422  # only real providers
    auth_client.put("/api/provider-keys/google", json={"key": "AIza" + "q" * 35})
    models = auth_client.get("/api/ai/models").json()["models"]
    google = [m for m in models if m["provider"] == "google"]
    assert google and all(m["configured"] for m in google)


def test_own_key_is_preferred_and_scoped_to_the_binding():
    bind_user_keys({"google": "AIza-user-key-1234567890abcdef"})
    try:
        assert provider_key("google") == "AIza-user-key-1234567890abcdef"
        assert provider_configured("google") and using_user_key("google")
    finally:
        bind_user_keys({})
    assert not using_user_key("google")


def test_requests_on_own_key_cost_no_credits(auth_client):
    auth_client.put("/api/provider-keys/openai", json={"key": "sk-proj-" + "k" * 40})
    with db_mod.SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        from app.services.usage_limits import status

        before = status(db, user)["weekly"]["used"]
        debit_usage(db, user, model_id="openai:gpt-4o", tokens_in=5000, tokens_out=5000, idempotency_key="byok-1")
        assert status(db, user)["weekly"]["used"] == before
        debit_usage(db, user, model_id="anthropic:claude-sonnet-4-5-20250929", tokens_in=5000, tokens_out=5000,
                    idempotency_key="byok-2")
        assert status(db, user)["weekly"]["used"] > before


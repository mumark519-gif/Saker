from app.db import SessionLocal
from app.models import User
from app.services.credits import debit_usage, ensure_wallet


def test_debit_idempotent(auth_client):
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        assert user is not None
        wallet = ensure_wallet(db, user)
        before = wallet.balance
        debit_usage(
            db,
            user,
            model_id="openai:gpt-4o-mini",
            tokens_in=1000,
            tokens_out=500,
            idempotency_key="idem-test-1",
        )
        mid = ensure_wallet(db, user).balance
        assert mid < before
        debit_usage(
            db,
            user,
            model_id="openai:gpt-4o-mini",
            tokens_in=1000,
            tokens_out=500,
            idempotency_key="idem-test-1",
        )
        after = ensure_wallet(db, user).balance
        assert after == mid

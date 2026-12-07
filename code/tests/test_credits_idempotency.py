from app.db import SessionLocal
from app.models import User
from app.services.credits import debit_usage
from app.services.usage_limits import status


def test_debit_idempotent(auth_client):
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        assert user is not None
        before = status(db, user)["weekly"]["used"]
        debit_usage(
            db,
            user,
            model_id="openai:gpt-4o-mini",
            tokens_in=1000,
            tokens_out=500,
            idempotency_key="idem-test-1",
        )
        mid = status(db, user)["weekly"]["used"]
        assert mid > before
        debit_usage(
            db,
            user,
            model_id="openai:gpt-4o-mini",
            tokens_in=1000,
            tokens_out=500,
            idempotency_key="idem-test-1",
        )
        after = status(db, user)["weekly"]["used"]
        assert after == mid

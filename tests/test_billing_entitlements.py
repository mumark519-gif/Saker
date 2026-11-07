import json
import sys
from types import SimpleNamespace

from app.api import billing
from app.models import Organization, Subscription, WebhookEvent


def _workspace(
    db,
    *,
    organization_id: str,
    plan: str = "free",
    customer_id: str | None = None,
    subscription_id: str | None = None,
) -> tuple[Organization, Subscription]:
    organization = Organization(
        id=organization_id,
        name=f"Workspace {organization_id}",
        owner_username="billing-owner",
        plan=plan,
    )
    subscription = Subscription(
        organization_id=organization_id,
        plan=plan,
        status="active",
        provider_customer_id=customer_id,
        provider_subscription_id=subscription_id,
    )
    db.add_all([organization, subscription])
    db.commit()
    return organization, subscription


def _stripe_event(event_id: str, event_type: str, obj: dict) -> dict:
    return {
        "id": event_id,
        "type": event_type,
        "data": {"object": obj},
    }


def test_checkout_event_synchronizes_subscription_and_organization(db_session):
    organization, subscription = _workspace(
        db_session,
        organization_id="org-checkout",
    )
    event = _stripe_event(
        "evt-checkout",
        "checkout.session.completed",
        {
            "id": "cs_checkout",
            "client_reference_id": organization.id,
            "customer": "cus_checkout",
            "subscription": "sub_checkout",
            "payment_status": "paid",
            "metadata": {
                "organization_id": organization.id,
                "plan": "pro",
            },
        },
    )

    assert billing.apply_stripe_event(db_session, event) is True
    db_session.flush()

    assert organization.plan == "pro"
    assert subscription.plan == "pro"
    assert subscription.status == "active"
    assert subscription.provider_customer_id == "cus_checkout"
    assert subscription.provider_subscription_id == "sub_checkout"


def test_subscription_event_resolves_workspace_by_provider_and_plan_by_price(
    db_session,
    monkeypatch,
):
    organization, subscription = _workspace(
        db_session,
        organization_id="org-price",
        customer_id="cus_price",
        subscription_id="sub_price",
    )
    monkeypatch.setenv("STRIPE_BUSINESS_PRICE_ID", "price_business")
    event = _stripe_event(
        "evt-subscription",
        "customer.subscription.updated",
        {
            "id": "sub_price",
            "customer": "cus_price",
            "status": "trialing",
            "metadata": {},
            "items": {
                "data": [
                    {"price": {"id": "price_business"}},
                ]
            },
        },
    )

    assert billing.apply_stripe_event(db_session, event) is True
    db_session.flush()

    assert organization.plan == "business"
    assert subscription.plan == "business"
    assert subscription.status == "trialing"


def test_payment_failure_downgrades_entitlements_and_webhook_is_idempotent(
    client,
    db_session,
    monkeypatch,
):
    organization, subscription = _workspace(
        db_session,
        organization_id="org-failed-payment",
        plan="business",
        customer_id="cus_failed",
        subscription_id="sub_failed",
    )
    event = _stripe_event(
        "evt-failed-payment",
        "invoice.payment_failed",
        {
            "id": "in_failed",
            "customer": "cus_failed",
            "subscription": "sub_failed",
            "metadata": {},
        },
    )

    class FakeWebhook:
        @staticmethod
        def construct_event(payload, signature, secret):
            assert signature == "test-signature"
            assert secret == "whsec_test"
            return event

    monkeypatch.setitem(sys.modules, "stripe", SimpleNamespace(Webhook=FakeWebhook))
    monkeypatch.setattr(
        billing,
        "settings",
        SimpleNamespace(stripe_webhook_secret="whsec_test"),
    )

    response = client.post(
        "/billing/webhook",
        content=json.dumps(event),
        headers={"stripe-signature": "test-signature"},
    )
    assert response.status_code == 200
    assert response.json() == {"received": True, "applied": True}

    db_session.expire_all()
    assert organization.plan == "free"
    assert subscription.plan == "free"
    assert subscription.status == "past_due"

    # A redelivery must not overwrite state changed by a later lifecycle event.
    organization.plan = "business"
    subscription.plan = "business"
    subscription.status = "active"
    db_session.commit()

    duplicate = client.post(
        "/billing/webhook",
        content=json.dumps(event),
        headers={"stripe-signature": "test-signature"},
    )
    assert duplicate.status_code == 200
    assert duplicate.json() == {"received": True, "duplicate": True}

    db_session.expire_all()
    assert organization.plan == "business"
    assert subscription.plan == "business"
    assert subscription.status == "active"
    assert (
        db_session.query(WebhookEvent)
        .filter(WebhookEvent.event_id == "evt-failed-payment")
        .count()
        == 1
    )


def test_subscription_deletion_without_metadata_downgrades_entitlements(db_session):
    organization, subscription = _workspace(
        db_session,
        organization_id="org-cancelled",
        plan="pro",
        customer_id="cus_cancelled",
        subscription_id="sub_cancelled",
    )
    event = _stripe_event(
        "evt-cancelled",
        "customer.subscription.deleted",
        {
            "id": "sub_cancelled",
            "customer": "cus_cancelled",
            "status": "canceled",
            "metadata": {},
        },
    )

    assert billing.apply_stripe_event(db_session, event) is True
    db_session.flush()

    assert organization.plan == "free"
    assert subscription.plan == "free"
    assert subscription.status == "cancelled"


def test_paid_invoice_can_restore_entitlement_from_nested_price(
    db_session,
    monkeypatch,
):
    organization, subscription = _workspace(
        db_session,
        organization_id="org-recovered",
        customer_id="cus_recovered",
        subscription_id="sub_recovered",
    )
    subscription.status = "past_due"
    db_session.commit()
    monkeypatch.setenv("STRIPE_PRO_PRICE_ID", "price_pro")
    event = _stripe_event(
        "evt-recovered",
        "invoice.payment_succeeded",
        {
            "id": "in_recovered",
            "customer": "cus_recovered",
            "parent": {
                "subscription_details": {
                    "subscription": "sub_recovered",
                    "metadata": {},
                }
            },
            "lines": {
                "data": [
                    {
                        "pricing": {
                            "price_details": {"price": "price_pro"},
                        }
                    }
                ]
            },
        },
    )

    assert billing.apply_stripe_event(db_session, event) is True
    db_session.flush()

    assert organization.plan == "pro"
    assert subscription.plan == "pro"
    assert subscription.status == "active"


def test_checkout_copies_metadata_to_created_subscription(db_session, monkeypatch):
    captured: dict = {}

    class FakeAdapter:
        def __init__(self, secret_key):
            assert secret_key == "sk_test"

        def available(self):
            return True

        def create_checkout(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(url="https://checkout.test/session", id="cs_test")

    monkeypatch.setenv("STRIPE_PRO_PRICE_ID", "price_pro")
    monkeypatch.setattr(billing, "StripeAdapter", FakeAdapter)
    monkeypatch.setattr(
        billing,
        "settings",
        SimpleNamespace(
            stripe_secret_key="sk_test",
            public_base_url="https://falcon.test",
        ),
    )

    response = billing.checkout(
        plan="pro",
        current_user="checkout-owner",
        db=db_session,
    )

    assert response == {
        "checkout_url": "https://checkout.test/session",
        "session_id": "cs_test",
    }
    assert captured["client_reference_id"] == captured["metadata"]["organization_id"]
    assert captured["metadata"]["plan"] == "pro"
    assert captured["subscription_data"]["metadata"] == captured["metadata"]

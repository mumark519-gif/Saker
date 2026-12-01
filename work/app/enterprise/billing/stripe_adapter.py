from __future__ import annotations


class StripeAdapter:
    def __init__(self, secret_key=None):
        self.secret_key = secret_key

    def available(self):
        return bool(self.secret_key)

    def _stripe(self):
        if not self.secret_key:
            raise RuntimeError("Stripe is not configured")
        import stripe
        stripe.api_key = self.secret_key
        return stripe

    def create_checkout(self, *args, **kwargs):
        return self._stripe().checkout.Session.create(*args, **kwargs)

    def create_billing_portal(self, customer_id: str, return_url: str):
        return self._stripe().billing_portal.Session.create(
            customer=customer_id,
            return_url=return_url,
        )

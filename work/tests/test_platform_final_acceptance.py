"""Platform honesty gates for commercial readiness — no fake live providers."""
from __future__ import annotations

import pytest
from billing_support import paid_auth as _auth

from app.connectors import BUILTIN_CONNECTORS
from app.services import booking_provider
from app.services.connector_service import install


def test_catalog_only_connectors_cannot_store_credentials(client):
    _, headers = _auth(client)
    catalog_ids = {c.id for c in BUILTIN_CONNECTORS if c.implementation_status == "catalog_only"}
    assert "slack" in catalog_ids
    assert "booking" in catalog_ids
    for connector_id in ("slack", "notion", "gmail", "google-drive", "shopify", "booking"):
        denied = client.post(
            f"/api/v1/connectors/{connector_id}/install",
            headers=headers,
            json={"config": {"token": "should-not-be-stored"}},
        )
        assert denied.status_code == 409, f"{connector_id}: {denied.text}"
        detail = str(denied.json().get("detail") or "").lower()
        assert "catalog" in detail or "live" in detail


def test_install_service_refuses_catalog_only(db_session):
    with pytest.raises(PermissionError, match="catalog"):
        install(db_session, "acceptance-user", "slack", {"token": "x"})


def test_github_remains_installable_before_verify(client):
    _, headers = _auth(client)
    response = client.post(
        "/api/v1/connectors/github/install",
        headers=headers,
        json={"config": {"access_token": "ghp_fixture_not_verified"}},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "configured"


def test_licensed_booking_adapter_never_claims_live_without_client():
    licensed = booking_provider.LicensedBookingAdapter(
        api_key="fixture", base_url="https://partner.example", partner_id="p1",
    )
    readiness = licensed.readiness()
    assert readiness["can_search"] is False
    assert readiness["can_book"] is False
    assert readiness["implementation_status"] == "unavailable"
    with pytest.raises(booking_provider.BookingProviderError):
        licensed.search(booking_provider.BookingGuestRequest(
            destination="Istanbul", check_in="2030-01-01", check_out="2030-01-03", guests=2,
        ))


def test_booking_catalog_entry_is_not_live_pat():
    booking = next(c for c in BUILTIN_CONNECTORS if c.id == "booking")
    assert booking.implementation_status == "catalog_only"
    github = next(c for c in BUILTIN_CONNECTORS if c.id == "github")
    assert github.implementation_status == "live_pat"

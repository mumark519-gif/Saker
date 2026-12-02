"""Hotel / travel booking provider boundary for Saker Work.

Live reservations require an authorized, configured provider. Test adapters are
explicitly labeled and never reported as live confirmations.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Protocol
from uuid import uuid4


class BookingProviderError(RuntimeError):
    """Raised when inventory or reservation cannot be completed honestly."""


@dataclass(frozen=True)
class BookingGuestRequest:
    destination: str
    check_in: str
    check_out: str
    guests: int
    budget: float | None = None
    currency: str = "USD"
    preferences: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class HotelOffer:
    offer_id: str
    hotel_name: str
    location: str
    rating: float | None
    nightly_rate: float
    total_price: float
    currency: str
    cancellation_policy: str
    provider: str
    source: str  # "live" | "test_adapter"


@dataclass(frozen=True)
class BookingConfirmation:
    confirmation_id: str
    offer_id: str
    hotel_name: str
    location: str
    check_in: str
    check_out: str
    guests: int
    total_price: float
    currency: str
    cancellation_policy: str
    provider: str
    source: str
    verified_at: str


# In-process ledger for the mock adapter only — proves idempotent confirmations
# across duplicate resume attempts in acceptance tests. Not durable storage.
_MOCK_CONFIRMATIONS: dict[str, BookingConfirmation] = {}


def clear_mock_booking_confirmations() -> None:
    """Reset mock confirmation ledger between tests."""
    _MOCK_CONFIRMATIONS.clear()


class BookingProvider(Protocol):
    id: str
    display_name: str
    implementation_status: str  # live | test_adapter | unavailable

    def readiness(self) -> dict[str, Any]:
        ...

    def search(self, request: BookingGuestRequest) -> list[HotelOffer]:
        ...

    def confirm(self, offer: HotelOffer, request: BookingGuestRequest, *, authorization_id: str) -> BookingConfirmation:
        ...


@dataclass
class UnavailableBookingProvider:
    id: str = "booking"
    display_name: str = "Authorized booking provider"
    implementation_status: str = "unavailable"

    def readiness(self) -> dict[str, Any]:
        return {
            "provider_id": self.id,
            "name": self.display_name,
            "implementation_status": self.implementation_status,
            "connected": False,
            "can_search": False,
            "can_book": False,
            "reason": (
                "No authorized booking provider credentials are configured. "
                "Saker will not invent inventory or confirm a reservation."
            ),
        }

    def search(self, request: BookingGuestRequest) -> list[HotelOffer]:
        raise BookingProviderError(self.readiness()["reason"])

    def confirm(self, offer: HotelOffer, request: BookingGuestRequest, *, authorization_id: str) -> BookingConfirmation:
        raise BookingProviderError(self.readiness()["reason"])


@dataclass
class MockBookingProvider:
    """Controlled test adapter. Confirmations are always labeled test_adapter."""

    id: str = "booking-mock"
    display_name: str = "Saker booking test adapter"
    implementation_status: str = "test_adapter"
    fail_search: bool = False
    fail_confirm: bool = False

    def readiness(self) -> dict[str, Any]:
        return {
            "provider_id": self.id,
            "name": self.display_name,
            "implementation_status": self.implementation_status,
            "connected": True,
            "can_search": not self.fail_search,
            "can_book": not self.fail_confirm,
            "reason": "Test adapter only — not a live reservation network.",
        }

    def search(self, request: BookingGuestRequest) -> list[HotelOffer]:
        if self.fail_search:
            raise BookingProviderError("Booking test adapter search failed (simulated).")
        base = 120.0 if request.budget is None else min(request.budget * 0.35, request.budget)
        nights = max(1, (date.fromisoformat(request.check_out) - date.fromisoformat(request.check_in)).days)
        offers: list[HotelOffer] = []
        for index, (name, rating, multiplier, cancel) in enumerate((
            ("Harbor View Inn", 4.4, 1.0, "Free cancellation until 24h before check-in"),
            ("Old Town Suites", 4.1, 0.85, "Non-refundable"),
            ("Central Station Hotel", 4.6, 1.25, "Free cancellation until 48h before check-in"),
        ), start=1):
            nightly = round(base * multiplier, 2)
            total = round(nightly * nights, 2)
            if request.budget is not None and total > request.budget:
                continue
            offer_id = hashlib.sha256(
                f"{request.destination}|{name}|{request.check_in}|{request.check_out}|{index}".encode()
            ).hexdigest()[:16]
            offers.append(HotelOffer(
                offer_id=offer_id,
                hotel_name=name,
                location=request.destination,
                rating=rating,
                nightly_rate=nightly,
                total_price=total,
                currency=request.currency,
                cancellation_policy=cancel,
                provider=self.id,
                source="test_adapter",
            ))
        if not offers:
            raise BookingProviderError("No inventory matched the requested destination, dates, and budget.")
        return offers

    def confirm(self, offer: HotelOffer, request: BookingGuestRequest, *, authorization_id: str) -> BookingConfirmation:
        if self.fail_confirm:
            raise BookingProviderError("Booking test adapter confirmation failed (simulated).")
        if not authorization_id.strip():
            raise BookingProviderError("Booking confirmation requires an exact authorization id.")
        if offer.source != "test_adapter" or offer.provider != self.id:
            raise BookingProviderError("Offer is not owned by the configured booking test adapter.")
        existing = _MOCK_CONFIRMATIONS.get(authorization_id)
        if existing is not None:
            if existing.offer_id != offer.offer_id:
                raise BookingProviderError(
                    "Authorization already confirmed a different offer; refusing duplicate consequential action."
                )
            return existing
        confirmation = BookingConfirmation(
            confirmation_id=f"TEST-{uuid4().hex[:10].upper()}",
            offer_id=offer.offer_id,
            hotel_name=offer.hotel_name,
            location=offer.location,
            check_in=request.check_in,
            check_out=request.check_out,
            guests=request.guests,
            total_price=offer.total_price,
            currency=offer.currency,
            cancellation_policy=offer.cancellation_policy,
            provider=self.id,
            source="test_adapter",
            verified_at=datetime.now(timezone.utc).isoformat(),
        )
        _MOCK_CONFIRMATIONS[authorization_id] = confirmation
        return confirmation


@dataclass
class LicensedBookingAdapter:
    """Production partner adapter scaffold. Never invents inventory or confirmations.

    Live execution requires operator credentials and a signed partner agreement.
    Until those are present, readiness reports can_search/can_book as false and
    search/confirm raise BookingProviderError.
    """

    id: str = "booking-licensed"
    display_name: str = "Licensed booking partner"
    implementation_status: str = "unavailable"
    api_key: str | None = None
    base_url: str | None = None
    partner_id: str | None = None

    REQUIRED_CREDENTIALS = (
        "FALCON_BOOKING_API_KEY",
        "FALCON_BOOKING_LIVE_URL",
        "FALCON_BOOKING_PARTNER_ID",
    )
    REQUIRED_AGREEMENTS = (
        "Signed licensed inventory distribution agreement with the booking partner",
        "Production webhook/callback endpoint registered for confirmation retrieval",
        "Operator authorization to perform paid reservations against the partner account",
    )

    def __post_init__(self) -> None:
        self.api_key = (self.api_key or os.getenv("FALCON_BOOKING_API_KEY") or "").strip() or None
        self.base_url = (self.base_url or os.getenv("FALCON_BOOKING_LIVE_URL") or "").strip() or None
        self.partner_id = (self.partner_id or os.getenv("FALCON_BOOKING_PARTNER_ID") or "").strip() or None
        # Credentials alone are insufficient without a merged live transport;
        # keep status unavailable until a real partner client is wired.
        self.implementation_status = "unavailable"

    def readiness(self) -> dict[str, Any]:
        missing = [
            name for name, value in (
                ("FALCON_BOOKING_API_KEY", self.api_key),
                ("FALCON_BOOKING_LIVE_URL", self.base_url),
                ("FALCON_BOOKING_PARTNER_ID", self.partner_id),
            )
            if not value
        ]
        return {
            "provider_id": self.id,
            "name": self.display_name,
            "implementation_status": self.implementation_status,
            "connected": False,
            "can_search": False,
            "can_book": False,
            "required_credentials": list(self.REQUIRED_CREDENTIALS),
            "required_agreements": list(self.REQUIRED_AGREEMENTS),
            "missing_credentials": missing,
            "capabilities": {
                "authentication": "required",
                "availability_lookup": "required",
                "price_verification": "required",
                "cancellation_terms": "required",
                "booking_confirmation": "required",
                "provider_reference": "required",
                "confirmation_retrieval": "required",
                "error_mapping": "required",
            },
            "reason": (
                "Licensed booking adapter is not live-ready. "
                "Configure partner credentials and complete the partner agreement before live execution. "
                + (f"Missing: {', '.join(missing)}. " if missing else "")
                + "Saker will not invent availability or confirmation numbers."
            ),
        }

    def search(self, request: BookingGuestRequest) -> list[HotelOffer]:
        raise BookingProviderError(self.readiness()["reason"])

    def confirm(self, offer: HotelOffer, request: BookingGuestRequest, *, authorization_id: str) -> BookingConfirmation:
        raise BookingProviderError(self.readiness()["reason"])

    def retrieve_confirmation(self, provider_reference: str) -> BookingConfirmation:
        raise BookingProviderError(self.readiness()["reason"])


def configured_booking_provider() -> BookingProvider:
    """Resolve the active booking provider from environment. Default: unavailable."""
    mode = (os.getenv("FALCON_BOOKING_PROVIDER") or "").strip().casefold()
    if mode in {"mock", "test", "test_adapter"}:
        if (os.getenv("APP_ENV") or "development").strip().casefold() == "production":
            # Invented hotels and confirmation numbers must never reach real users.
            return UnavailableBookingProvider()
        return MockBookingProvider(
            fail_search=os.getenv("FALCON_BOOKING_FAIL_SEARCH", "").strip() in {"1", "true", "yes"},
            fail_confirm=os.getenv("FALCON_BOOKING_FAIL_CONFIRM", "").strip() in {"1", "true", "yes"},
        )
    if mode in {"licensed", "live", "partner"} or os.getenv("FALCON_BOOKING_API_KEY") or os.getenv("FALCON_BOOKING_LIVE_URL"):
        # Interface readiness only — never reports live success without a wired partner client.
        return LicensedBookingAdapter()
    return UnavailableBookingProvider()


def offer_dict(offer: HotelOffer) -> dict[str, Any]:
    return asdict(offer)


def confirmation_dict(confirmation: BookingConfirmation) -> dict[str, Any]:
    return asdict(confirmation)

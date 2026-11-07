"""Hotel booking Work helpers — inventory, approval, confirmation (never fake live)."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from app.services.booking_provider import (
    BookingGuestRequest,
    BookingProviderError,
    HotelOffer,
    confirmation_dict,
    configured_booking_provider,
    offer_dict,
)

_DEST = re.compile(r"\b(?:in|near|at)\s+([A-Za-z][A-Za-z .'-]{1,60})")
_NIGHTS = re.compile(r"\b(?:for\s+)?(\d+)\s+nights?\b", re.I)
_GUESTS = re.compile(
    r"\b(\d+)\s+(?:adult|adults|guest|guests|people|person)\b|"
    r"\bfor\s+(one|two|three|four|five|\d+)\s+(?:adult|adults|guest|guests|people|person)\b",
    re.I,
)
_BUDGET = re.compile(r"(?:[$€£]\s?(\d+(?:\.\d+)?)|\b(?:budget|under|up to|maximum|max)\s+(?:is\s+)?(?:[$€£]\s?)?(\d+(?:\.\d+)?))", re.I)
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def is_hotel_booking_goal(goal: str) -> bool:
    text = " ".join(str(goal or "").lower().split())
    return bool(re.search(r"\b(?:book|reserve)\b.*\b(?:hotel|room|accommodation)\b", text))


def parse_booking_request(goal: str) -> BookingGuestRequest | None:
    """Extract a scoped booking request when essentials are present; else None."""
    text = " ".join(str(goal or "").split())
    if not is_hotel_booking_goal(text):
        return None
    dest = _DEST.search(text)
    nights_m = _NIGHTS.search(text)
    guests_m = _GUESTS.search(text)
    budget_m = _BUDGET.search(text)
    if not (dest and nights_m and guests_m):
        return None
    # Relative dates: tomorrow + N nights when absolute dates are absent.
    lower = text.lower()
    today = date.today()
    if "tomorrow" in lower:
        check_in = today + timedelta(days=1)
    elif "today" in lower or "tonight" in lower:
        check_in = today
    else:
        # Require an explicit relative anchor for the test adapter; absolute ISO dates optional.
        iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
        if not iso:
            return None
        check_in = date.fromisoformat(iso.group(1))
    nights = int(nights_m.group(1))
    check_out = check_in + timedelta(days=nights)
    raw_guests = guests_m.group(1) or guests_m.group(2)
    guests = _WORDS.get(str(raw_guests).lower(), int(raw_guests))
    budget = None
    currency = "USD"
    if budget_m:
        amount = budget_m.group(1) or budget_m.group(2)
        budget = float(amount)
        if "€" in budget_m.group(0):
            currency = "EUR"
        elif "£" in budget_m.group(0):
            currency = "GBP"
    return BookingGuestRequest(
        destination=dest.group(1).strip(" .,!"),
        check_in=check_in.isoformat(),
        check_out=check_out.isoformat(),
        guests=guests,
        budget=budget,
        currency=currency,
    )


def provider_readiness() -> dict[str, Any]:
    return configured_booking_provider().readiness()


def search_inventory(goal: str) -> dict[str, Any]:
    request = parse_booking_request(goal)
    if request is None:
        raise BookingProviderError(
            "Hotel booking is missing essential fields (destination, dates, occupancy)."
        )
    provider = configured_booking_provider()
    readiness = provider.readiness()
    if not readiness.get("can_search"):
        raise BookingProviderError(str(readiness.get("reason") or "Booking provider is not ready."))
    offers = provider.search(request)
    return {
        "request": {
            "destination": request.destination,
            "check_in": request.check_in,
            "check_out": request.check_out,
            "guests": request.guests,
            "budget": request.budget,
            "currency": request.currency,
        },
        "provider": readiness,
        "offers": [offer_dict(item) for item in offers],
    }


def select_offer(inventory: dict[str, Any], offer_id: str | None = None) -> dict[str, Any]:
    offers = list(inventory.get("offers") or [])
    if not offers:
        raise BookingProviderError("No hotel offers are available to select.")
    if offer_id:
        match = next((item for item in offers if item.get("offer_id") == offer_id), None)
        if match is None:
            raise BookingProviderError("The selected hotel offer is no longer available.")
        return match
    # Default selection is the cheapest total — still requires explicit booking approval.
    return min(offers, key=lambda item: float(item.get("total_price") or 0))


def confirm_selected_offer(
    inventory: dict[str, Any],
    offer: dict[str, Any],
    *,
    authorization_id: str,
) -> dict[str, Any]:
    request_data = inventory.get("request") or {}
    request = BookingGuestRequest(
        destination=str(request_data["destination"]),
        check_in=str(request_data["check_in"]),
        check_out=str(request_data["check_out"]),
        guests=int(request_data["guests"]),
        budget=request_data.get("budget"),
        currency=str(request_data.get("currency") or "USD"),
    )
    hotel = HotelOffer(
        offer_id=str(offer["offer_id"]),
        hotel_name=str(offer["hotel_name"]),
        location=str(offer["location"]),
        rating=offer.get("rating"),
        nightly_rate=float(offer["nightly_rate"]),
        total_price=float(offer["total_price"]),
        currency=str(offer["currency"]),
        cancellation_policy=str(offer["cancellation_policy"]),
        provider=str(offer["provider"]),
        source=str(offer["source"]),
    )
    provider = configured_booking_provider()
    readiness = provider.readiness()
    if not readiness.get("can_book"):
        raise BookingProviderError(str(readiness.get("reason") or "Booking provider cannot confirm."))
    if hotel.source == "live" and readiness.get("implementation_status") != "live":
        raise BookingProviderError("Live offers cannot be confirmed without a live provider.")
    confirmation = provider.confirm(hotel, request, authorization_id=authorization_id)
    payload = confirmation_dict(confirmation)
    payload["authorization_id"] = authorization_id
    payload["live"] = confirmation.source == "live"
    return payload

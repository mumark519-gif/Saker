"""Authenticated finance watchlist and threshold-alert API."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.finance.data import (
    AssetType,
    FinanceDataAuthenticationError,
    FinanceDataError,
    FinanceDataNotFoundError,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataValidationError,
    create_finance_data_provider,
)
from app.finance.instruments import normalize_alert_symbol, normalize_instrument
from app.finance.monitoring import (
    evaluate_alert,
    evaluate_due_alerts,
    serialize_alert,
    serialize_alert_event,
    utc_timestamp,
)
from app.models import (
    FinanceAlert,
    FinanceAlertEvent,
    FinanceWatchlist,
    FinanceWatchlistItem,
    Project,
)

router = APIRouter(prefix="/finance", tags=["finance"])


class WatchlistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    project_id: str | None = None


class WatchlistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class WatchlistItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1, max_length=32)
    asset_type: AssetType = AssetType.STOCK
    notes: str = Field(default="", max_length=2000)

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return normalize_alert_symbol(value)

    @model_validator(mode="after")
    def validate_instrument(self):
        # Watchlist items have no separate quote field: pairs must be complete.
        self.symbol, _ = normalize_instrument(self.symbol, self.asset_type)
        return self


class AlertCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1, max_length=32)
    asset_type: AssetType = AssetType.STOCK
    condition: Literal["above", "below"]
    threshold: float = Field(strict=True, allow_inf_nan=False)
    quote_currency: str | None = Field(default=None, min_length=3, max_length=3)
    label: str = Field(default="", max_length=240)
    watchlist_id: str | None = None
    check_interval_minutes: int = Field(default=15, ge=1, le=10080)

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return normalize_alert_symbol(value)

    @field_validator("threshold")
    @classmethod
    def validate_threshold(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Alert threshold must be finite.")
        return value

    @field_validator("quote_currency")
    @classmethod
    def validate_quote_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("quote_currency must be a three-letter currency code.")
        return normalized

    @model_validator(mode="after")
    def validate_currency_pair(self):
        self.symbol, self.quote_currency = normalize_instrument(self.symbol, self.asset_type, self.quote_currency)
        if self.asset_type != AssetType.COMMODITY and self.threshold < 0:
            raise ValueError("Price and exchange-rate thresholds cannot be negative.")
        return self


class AlertUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: Literal["above", "below"] | None = None
    threshold: float | None = Field(default=None, strict=True, allow_inf_nan=False)
    label: str | None = Field(default=None, max_length=240)
    enabled: bool | None = None
    check_interval_minutes: int | None = Field(default=None, ge=1, le=10080)

    @field_validator("threshold")
    @classmethod
    def validate_threshold(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Alert threshold must be finite.")
        return value


@router.post("/watchlists", status_code=status.HTTP_201_CREATED)
def create_watchlist(
    body: WatchlistCreate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.project_id:
        _owned_project(db, body.project_id, current_user)
    now = datetime.now(timezone.utc)
    watchlist = FinanceWatchlist(
        id=uuid4().hex,
        username=current_user,
        project_id=body.project_id,
        name=body.name.strip(),
        description=body.description.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(watchlist)
    db.commit()
    db.refresh(watchlist)
    return _serialize_watchlist(watchlist)


@router.get("/watchlists")
def list_watchlists(
    project_id: str | None = Query(default=None),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(FinanceWatchlist).filter(FinanceWatchlist.username == current_user)
    if project_id is not None:
        _owned_project(db, project_id, current_user)
        query = query.filter(FinanceWatchlist.project_id == project_id)
    rows = query.order_by(FinanceWatchlist.updated_at.desc()).limit(300).all()
    counts = _watchlist_counts(db, current_user, [row.id for row in rows])
    return [
        _serialize_watchlist(
            row,
            item_count=counts.get(row.id, {}).get("items", 0),
            alert_count=counts.get(row.id, {}).get("alerts", 0),
        )
        for row in rows
    ]


@router.get("/watchlists/{watchlist_id}")
def get_watchlist(
    watchlist_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    watchlist = _owned_watchlist(db, watchlist_id, current_user)
    items = (
        db.query(FinanceWatchlistItem)
        .filter(
            FinanceWatchlistItem.watchlist_id == watchlist.id,
            FinanceWatchlistItem.username == current_user,
        )
        .order_by(FinanceWatchlistItem.created_at.asc())
        .all()
    )
    alerts = (
        db.query(FinanceAlert)
        .filter(
            FinanceAlert.watchlist_id == watchlist.id,
            FinanceAlert.username == current_user,
        )
        .order_by(FinanceAlert.created_at.desc())
        .all()
    )
    return _serialize_watchlist(watchlist, items=items, alerts=alerts)


@router.patch("/watchlists/{watchlist_id}")
def update_watchlist(
    watchlist_id: str,
    body: WatchlistUpdate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    watchlist = _owned_watchlist(db, watchlist_id, current_user)
    updates = {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if value is not None
    }
    if "name" in updates:
        watchlist.name = updates["name"].strip()
    if "description" in updates:
        watchlist.description = (updates["description"] or "").strip()
    watchlist.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(watchlist)
    return _serialize_watchlist(watchlist)


@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist(
    watchlist_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    watchlist = _owned_watchlist(db, watchlist_id, current_user)
    db.query(FinanceWatchlistItem).filter(
        FinanceWatchlistItem.watchlist_id == watchlist.id,
        FinanceWatchlistItem.username == current_user,
    ).delete(synchronize_session=False)
    db.query(FinanceAlert).filter(
        FinanceAlert.watchlist_id == watchlist.id,
        FinanceAlert.username == current_user,
    ).update({FinanceAlert.watchlist_id: None}, synchronize_session=False)
    db.delete(watchlist)
    db.commit()
    return {"deleted": True, "id": watchlist_id}


@router.post("/watchlists/{watchlist_id}/items", status_code=status.HTTP_201_CREATED)
def add_watchlist_item(
    watchlist_id: str,
    body: WatchlistItemCreate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    watchlist = _owned_watchlist(db, watchlist_id, current_user)
    item = FinanceWatchlistItem(
        id=uuid4().hex,
        watchlist_id=watchlist.id,
        username=current_user,
        symbol=body.symbol,
        asset_type=body.asset_type.value,
        notes=body.notes.strip(),
        created_at=datetime.now(timezone.utc),
    )
    watchlist.updated_at = datetime.now(timezone.utc)
    db.add(item)
    db.add(watchlist)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Instrument is already in this watchlist") from exc
    db.refresh(item)
    return _serialize_watchlist_item(item)


@router.delete("/watchlists/{watchlist_id}/items/{item_id}")
def remove_watchlist_item(
    watchlist_id: str,
    item_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    watchlist = _owned_watchlist(db, watchlist_id, current_user)
    item = (
        db.query(FinanceWatchlistItem)
        .filter(
            FinanceWatchlistItem.id == item_id,
            FinanceWatchlistItem.watchlist_id == watchlist.id,
            FinanceWatchlistItem.username == current_user,
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    db.delete(item)
    watchlist.updated_at = datetime.now(timezone.utc)
    db.add(watchlist)
    db.commit()
    return {"deleted": True, "id": item_id}


@router.post("/alerts", status_code=status.HTTP_201_CREATED)
def create_alert(
    body: AlertCreate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.watchlist_id:
        _owned_watchlist(db, body.watchlist_id, current_user)
    now = datetime.now(timezone.utc)
    alert = FinanceAlert(
        id=uuid4().hex,
        username=current_user,
        watchlist_id=body.watchlist_id,
        symbol=body.symbol,
        asset_type=body.asset_type.value,
        condition=body.condition,
        threshold=body.threshold,
        quote_currency=body.quote_currency,
        label=body.label.strip(),
        enabled=1,
        status="active",
        check_interval_minutes=body.check_interval_minutes,
        next_check_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return serialize_alert(alert)


@router.get("/alerts")
def list_alerts(
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(FinanceAlert).filter(FinanceAlert.username == current_user)
    if status_filter:
        query = query.filter(FinanceAlert.status == status_filter.strip().lower())
    return [
        serialize_alert(item)
        for item in query.order_by(FinanceAlert.created_at.desc()).limit(500).all()
    ]


@router.post("/alerts/evaluate-due")
def evaluate_user_alerts(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        results = evaluate_due_alerts(db, username=current_user, limit=limit)
    except FinanceDataError as exc:
        _raise_finance_error(exc)
    return {"evaluated": len(results), "results": results}


@router.get("/alerts/{alert_id}")
def get_alert(
    alert_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = _owned_alert(db, alert_id, current_user)
    events = (
        db.query(FinanceAlertEvent)
        .filter(
            FinanceAlertEvent.alert_id == alert.id,
            FinanceAlertEvent.username == current_user,
        )
        .order_by(FinanceAlertEvent.id.desc())
        .limit(300)
        .all()
    )
    payload = serialize_alert(alert)
    payload["events"] = [serialize_alert_event(event) for event in events]
    return payload


@router.patch("/alerts/{alert_id}")
def update_alert(
    alert_id: str,
    body: AlertUpdate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = _owned_alert(db, alert_id, current_user)
    updates = {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if value is not None
    }
    now = datetime.now(timezone.utc)
    if "threshold" in updates and alert.asset_type != AssetType.COMMODITY.value and updates["threshold"] < 0:
        raise HTTPException(status_code=422, detail="Price and exchange-rate thresholds cannot be negative.")
    for key in ("condition", "threshold", "label", "check_interval_minutes"):
        if key in updates:
            setattr(alert, key, updates[key])
    if "enabled" in updates:
        alert.enabled = int(updates["enabled"])
        alert.status = "active" if updates["enabled"] else "paused"
        alert.next_check_at = now if updates["enabled"] else None
        if updates["enabled"]:
            alert.triggered_at = None
    elif alert.enabled and {"condition", "threshold", "check_interval_minutes"}.intersection(updates):
        alert.next_check_at = now
    alert.updated_at = now
    db.commit()
    db.refresh(alert)
    return serialize_alert(alert)


@router.delete("/alerts/{alert_id}")
def delete_alert(
    alert_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = _owned_alert(db, alert_id, current_user)
    db.query(FinanceAlertEvent).filter(
        FinanceAlertEvent.alert_id == alert.id,
        FinanceAlertEvent.username == current_user,
    ).delete(synchronize_session=False)
    db.delete(alert)
    db.commit()
    return {"deleted": True, "id": alert_id}


@router.post("/alerts/{alert_id}/evaluate")
def evaluate_user_alert(
    alert_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = _owned_alert(db, alert_id, current_user)
    if not alert.enabled:
        raise HTTPException(status_code=409, detail="Alert is paused or already triggered")
    try:
        result = evaluate_alert(db, alert, provider_factory=create_finance_data_provider)
        if result.get("skipped"):
            raise HTTPException(status_code=409, detail="Alert changed while checking; refresh before retrying.")
        if result.get("error"):
            code = result["error_code"]
            error_status = 429 if code == "finance_data_rate_limited" else 422 if code == "invalid_finance_data_request" else 503
            raise HTTPException(status_code=error_status, detail={"code": code, "message": result["error"]})
        return result
    except FinanceDataError as exc:
        _raise_finance_error(exc)


def _owned_project(db: Session, project_id: str, username: str) -> Project:
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.username == username)
        .first()
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _owned_watchlist(db: Session, watchlist_id: str, username: str) -> FinanceWatchlist:
    row = (
        db.query(FinanceWatchlist)
        .filter(FinanceWatchlist.id == watchlist_id, FinanceWatchlist.username == username)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return row


def _owned_alert(db: Session, alert_id: str, username: str) -> FinanceAlert:
    row = (
        db.query(FinanceAlert)
        .filter(FinanceAlert.id == alert_id, FinanceAlert.username == username)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Finance alert not found")
    return row


def _serialize_watchlist_item(item: FinanceWatchlistItem) -> dict:
    return {
        "id": item.id,
        "watchlist_id": item.watchlist_id,
        "symbol": item.symbol,
        "asset_type": item.asset_type,
        "notes": item.notes,
        "created_at": utc_timestamp(item.created_at),
    }


def _serialize_watchlist(
    watchlist: FinanceWatchlist,
    *,
    items: list[FinanceWatchlistItem] | None = None,
    alerts: list[FinanceAlert] | None = None,
    item_count: int | None = None,
    alert_count: int | None = None,
) -> dict:
    payload = {
        "id": watchlist.id,
        "project_id": watchlist.project_id,
        "name": watchlist.name,
        "description": watchlist.description,
        "created_at": utc_timestamp(watchlist.created_at),
        "updated_at": utc_timestamp(watchlist.updated_at),
    }
    if items is not None:
        payload["items"] = [_serialize_watchlist_item(item) for item in items]
        payload["item_count"] = len(items)
    elif item_count is not None:
        payload["item_count"] = item_count
    if alerts is not None:
        payload["alerts"] = [serialize_alert(alert) for alert in alerts]
        payload["alert_count"] = len(alerts)
    elif alert_count is not None:
        payload["alert_count"] = alert_count
    return payload


def _watchlist_counts(db: Session, username: str, watchlist_ids: list[str]) -> dict[str, dict[str, int]]:
    counts = {watchlist_id: {"items": 0, "alerts": 0} for watchlist_id in watchlist_ids}
    if not watchlist_ids:
        return counts
    for item in db.query(FinanceWatchlistItem).filter(
        FinanceWatchlistItem.username == username,
        FinanceWatchlistItem.watchlist_id.in_(watchlist_ids),
    ):
        counts[item.watchlist_id]["items"] += 1
    for alert in db.query(FinanceAlert).filter(
        FinanceAlert.username == username,
        FinanceAlert.watchlist_id.in_(watchlist_ids),
    ):
        counts[alert.watchlist_id]["alerts"] += 1
    return counts


def _raise_finance_error(error: FinanceDataError) -> None:
    detail = {"code": error.code, "message": str(error), "provider": error.provider}
    if isinstance(error, FinanceDataValidationError):
        raise HTTPException(status_code=422, detail=detail) from error
    if isinstance(error, FinanceDataNotFoundError):
        raise HTTPException(status_code=404, detail=detail) from error
    if isinstance(error, FinanceDataRateLimitError):
        raise HTTPException(status_code=429, detail=detail, headers={"Retry-After": "60"}) from error
    if isinstance(error, (FinanceDataAuthenticationError, FinanceDataUnavailableError)):
        raise HTTPException(status_code=503, detail=detail) from error
    raise HTTPException(status_code=502, detail=detail) from error

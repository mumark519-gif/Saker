"""Persistent, non-secret process telemetry for Falcon background services."""
from __future__ import annotations

import logging
import os
import socket
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from threading import Event, Lock, Thread
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import RuntimeHeartbeat

ROLES = ("worker", "scheduler")
STALE_AFTER_SECONDS = {"worker": 60, "scheduler": 90}
logger = logging.getLogger(__name__)


def new_instance_id() -> str:
    if os.environ.get("FALCON_RUNTIME_CONTAINER_IDENTITY") == "true":
        return container_instance_id()
    return uuid4().hex


def container_instance_id() -> str:
    """Stable identity shared by one service container and its separate health probe."""
    return sha256(socket.gethostname().encode("utf-8")).hexdigest()[:32]


class HeartbeatLoop:
    """One process-level renewal thread, independent of foreground transactions."""

    def __init__(self, session_factory, instance_id: str, role: str, cycles: int,
                 *, interval_seconds: float = 10.0) -> None:
        self.session_factory = session_factory
        self.instance_id = instance_id
        self.role = role
        self.cycles = cycles
        self.phase = "idle"
        self.error_type: str | None = None
        self.interval_seconds = interval_seconds
        self._stop = Event()
        self._lock = Lock()
        self._thread: Thread | None = None

    def _pulse(self) -> None:
        with self._lock:
            with self.session_factory() as db:
                record_heartbeat(db, self.instance_id, self.role, self.phase, self.cycles,
                                 error_type=self.error_type)

    def update(self, phase: str, cycles: int, *, error_type: str | None = None,
               immediate: bool = False) -> None:
        if phase not in ("idle", "busy", "error"):
            raise ValueError("Unknown runtime phase")
        with self._lock:
            self.phase = phase
            self.cycles = cycles
            self.error_type = error_type
        if immediate:
            try:
                self._pulse()
            except Exception as exc:
                logger.error("%s heartbeat update failed (%s)", self.role, type(exc).__name__)

    def start(self) -> None:
        try:
            self._pulse()
        except Exception as exc:
            logger.error("%s initial heartbeat failed (%s)", self.role, type(exc).__name__)

        def renew() -> None:
            while not self._stop.wait(self.interval_seconds):
                try:
                    self._pulse()
                except Exception as exc:
                    logger.error("%s heartbeat renewal failed (%s)", self.role, type(exc).__name__)

        self._thread = Thread(target=renew, name=f"{self.role}-heartbeat", daemon=True)
        self._thread.start()

    def stop(self) -> bool:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            return not self._thread.is_alive()
        return True


def record_heartbeat(
    db: Session, instance_id: str, role: str, phase: str, cycles: int,
    *, error_type: str | None = None, observed_at: datetime | None = None,
) -> RuntimeHeartbeat:
    if role not in ROLES:
        raise ValueError("Unknown runtime role")
    if phase not in ("starting", "busy", "idle", "error"):
        raise ValueError("Unknown runtime phase")
    when = observed_at or datetime.now(timezone.utc)
    # RuntimeHeartbeat uses timezone-naive DateTime columns. Passing an aware
    # value to PostgreSQL's timestamp-without-time-zone type makes the server
    # first convert it to the session timezone. The reader intentionally treats
    # naive values as UTC, so persist canonical naive UTC on every backend.
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    row = db.get(RuntimeHeartbeat, instance_id)
    if row is None:
        row = RuntimeHeartbeat(id=instance_id, role=role, started_at=when)
        db.add(row)
    elif row.role != role:
        raise ValueError("Runtime instance role cannot change")
    row.observed_at = when
    row.phase = phase
    row.cycles = cycles
    if error_type is not None:
        row.last_error_type = error_type[:120]
    db.commit()
    return row


def runtime_status(db: Session, *, now: datetime | None = None, instance_id: str | None = None) -> dict:
    observed = now or datetime.now(timezone.utc)
    observed_db = observed.astimezone(timezone.utc).replace(tzinfo=None) if observed.tzinfo else observed
    result = {}
    for role in ROLES:
        rows = db.query(RuntimeHeartbeat).filter(RuntimeHeartbeat.role == role)
        if instance_id is not None:
            rows = rows.filter(RuntimeHeartbeat.id == instance_id)
        # Prefer a valid observation so legacy rows accidentally written in a
        # server-local timezone cannot mask current healthy replicas for hours.
        row = rows.filter(RuntimeHeartbeat.observed_at <= observed_db).order_by(
            RuntimeHeartbeat.observed_at.desc()
        ).first()
        if row is None:
            row = rows.order_by(RuntimeHeartbeat.observed_at.desc()).first()
        if row is None:
            result[role] = {"status": "missing", "instance_id": None}
            continue
        last = row.observed_at
        last = last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last.astimezone(timezone.utc)
        age = max(0, (observed - last).total_seconds())
        result[role] = {
            "status": "unknown" if last > observed else "stale" if age > STALE_AFTER_SECONDS[role]
            else "error" if row.phase == "error" else "fresh",
            "instance_id": row.id,
            "phase": row.phase,
            "cycles": row.cycles,
            "last_error_type": row.last_error_type,
            "observed_at": last,
            "age_seconds": round(age, 1),
        }
    return {"healthy": all(item["status"] == "fresh" for item in result.values()), "roles": result}


def worker_availability(db: Session, *, now: datetime | None = None) -> dict:
    """Public heartbeat evidence, never process identities or exception details."""
    observed = now or datetime.now(timezone.utc)
    cutoff = observed - timedelta(seconds=STALE_AFTER_SECONDS["worker"])
    rows = db.query(RuntimeHeartbeat).filter(RuntimeHeartbeat.role == "worker")
    healthy = rows.filter(
        RuntimeHeartbeat.observed_at >= cutoff, RuntimeHeartbeat.observed_at <= observed,
        RuntimeHeartbeat.phase.in_(("idle", "busy", "starting")),
    ).order_by(RuntimeHeartbeat.observed_at.desc()).first()
    latest = healthy or rows.order_by(RuntimeHeartbeat.observed_at.desc()).first()
    if latest is None:
        return {"status": "missing", "observed_at": None}
    when = latest.observed_at
    when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)
    status = ("available" if healthy else "unknown" if when > observed else
              "stale" if when < cutoff else "error")
    return {"status": status, "observed_at": when}

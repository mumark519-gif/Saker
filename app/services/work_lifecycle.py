"""Canonical Falcon Work V1 lifecycle vocabulary.

Internal storage keeps the historical status strings used by the durable runner
(`pending`, `waiting_approval`, `blocked`, …). Public API responses also expose
the V1 lifecycle names required by the product contract.
"""
from __future__ import annotations

from typing import Any, Mapping

# Product-facing lifecycle (definition of done §2).
LIFECYCLE_STATES = frozenset({
    "queued",
    "planning",
    "running",
    "awaiting_input",
    "awaiting_approval",
    "paused",
    "recovering",
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
})

_INTERNAL_TO_LIFECYCLE = {
    "pending": "queued",
    "queued": "queued",
    "created": "queued",
    "planning": "planning",
    "running": "running",
    "repairing": "running",
    "verifying": "running",
    "waiting_approval": "awaiting_approval",
    "awaiting_approval": "awaiting_approval",
    "awaiting_input": "awaiting_input",
    "paused": "paused",
    "recovering": "recovering",
    "blocked": "failed",
    "failed": "failed",
    "cancelled": "cancelled",
    "completed": "completed",
    "partially_completed": "partially_completed",
    "needs_attention": "partially_completed",
}


def public_lifecycle(
    status: str,
    *,
    worker_active: bool = False,
    pause_requested: bool = False,
    has_partial_artifacts: bool = False,
    proof_available: bool | None = None,
    error: str | None = None,
) -> str:
    """Map a persisted job status onto the V1 lifecycle contract."""
    raw = str(status or "").strip()
    if raw == "completed" and proof_available is False:
        return "partially_completed"
    if raw == "blocked" and has_partial_artifacts:
        return "partially_completed"
    if raw == "running" and pause_requested and not worker_active:
        return "recovering"
    if raw == "blocked" and error and "missing" in error.casefold():
        return "awaiting_input"
    return _INTERNAL_TO_LIFECYCLE.get(raw, "failed" if raw else "queued")


def lifecycle_payload(job_like: Any, *, proof_available: bool | None = None) -> dict[str, Any]:
    """Attach lifecycle fields without replacing the durable internal status."""
    status = getattr(job_like, "status", None)
    if isinstance(job_like, Mapping):
        status = job_like.get("status", status)
        worker_active = bool(job_like.get("worker_active"))
        pause_requested = bool(job_like.get("pause_requested"))
        artifacts = job_like.get("artifacts") or []
        error = job_like.get("error")
        if proof_available is None:
            proof_available = job_like.get("proof_available")
    else:
        worker_active = bool(getattr(job_like, "worker_active", False))
        pause_requested = bool(getattr(job_like, "pause_requested", False))
        artifacts = getattr(job_like, "artifacts_json", None) or []
        error = getattr(job_like, "error", None)
    has_partial = bool(artifacts) and status not in {"completed", "cancelled"}
    lifecycle = public_lifecycle(
        str(status or ""),
        worker_active=worker_active,
        pause_requested=pause_requested,
        has_partial_artifacts=has_partial,
        proof_available=proof_available,
        error=str(error) if error else None,
    )
    return {
        "lifecycle": lifecycle,
        "lifecycle_states": sorted(LIFECYCLE_STATES),
    }

"""Shareable proof receipts.

A share link lets someone without an account see what Saker did and the
evidence behind it, without exposing the work itself. Links are signed with
the server secret and tied to a per-job nonce kept in ``plan_json``, so the
owner can revoke every link for a job by rotating the nonce. No migration is
needed and no token is stored in plain form.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.settings import settings
from app.models import WorkJob, WorkStep
from app.services.work_proof import completion_proof_available

_KEY = "proof_share"


def _sign(job_id: str, nonce: str) -> str:
    mac = hmac.new(settings.secret_key.encode(), f"proof-share:{job_id}:{nonce}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:18]).decode().rstrip("=")


def proof_digest(proof: dict) -> str:
    """A stable fingerprint of the verified proof, shown on the receipt."""
    canonical = json.dumps(proof, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def share_state(job: WorkJob) -> dict | None:
    state = (job.plan_json or {}).get(_KEY)
    return state if isinstance(state, dict) and state.get("nonce") else None


def token_for(job: WorkJob) -> str | None:
    state = share_state(job)
    return f"{job.id}.{_sign(job.id, state['nonce'])}" if state else None


def enable(db: Session, job: WorkJob, *, require_proof: bool = True) -> str:
    if require_proof and not completion_proof_available(db, job):
        raise ValueError("Only work that passed verification can be shared.")
    if not share_state(job):
        plan = dict(job.plan_json or {})
        plan[_KEY] = {"nonce": secrets.token_urlsafe(12), "created_at": datetime.now(timezone.utc).isoformat()}
        job.plan_json = plan
        flag_modified(job, "plan_json")
    return token_for(job)  # type: ignore[return-value]


def revoke(job: WorkJob) -> None:
    plan = dict(job.plan_json or {})
    if plan.pop(_KEY, None) is not None:
        job.plan_json = plan
        flag_modified(job, "plan_json")


def resolve(db: Session, token: str, *, require_proof: bool = True) -> WorkJob | None:
    job_id, _, signature = token.partition(".")
    if not job_id or not signature or len(token) > 200:
        return None
    job = db.query(WorkJob).filter_by(id=job_id).first()
    state = share_state(job) if job else None
    if not job or not state or not hmac.compare_digest(signature, _sign(job.id, state["nonce"])):
        return None
    if not require_proof:
        return job
    return job if completion_proof_available(db, job) else None


def public_receipt(db: Session, job: WorkJob) -> dict:
    """What a stranger may see: titles, counts and the check, never contents."""
    proof = job.proof_json or {}
    titles = {row.id: row.title for row in db.query(WorkStep).filter_by(job_id=job.id).all()}
    steps = [{"title": titles.get(item.get("step_id"), "Step"), "evidence": len(item.get("observation_ids") or [])}
             for item in proof.get("steps", []) if isinstance(item, dict)]
    verification = proof.get("verification") or {}
    return {
        "receipt_id": job.id[:8],
        "title": job.title or job.goal,
        "verified_at": proof.get("verified_at") or verification.get("verified_at"),
        "steps": steps,
        "evidence_records": sum(item["evidence"] for item in steps),
        "deliverables": len(proof.get("deliverables") or []),
        "checks_passed": verification.get("verified") is True,
        # "passed" means an independent reviewer found the result does what was asked.
        "outcome_review": (proof.get("outcome_review") or {}).get("status"),
        "accepted_by_owner": ((job.criterion_json or {}).get("user_review") or {}).get("verdict") == "accepted",
        "digest": proof_digest(proof),
        "issuer": "Saker Work by Falcon",
    }

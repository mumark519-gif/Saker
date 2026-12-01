"""Deterministic risk escalation for exact external actions, never model confidence."""
from __future__ import annotations

import re
from typing import Any, Mapping

from app.intelligence.classification import classify_task
from app.intelligence.contracts import RiskLevel

_DESTRUCTIVE_CONTROL = re.compile(r"\b(?:delete|remove|erase|destroy|purge|wipe|terminate|drop)\b", re.I)
_DESTRUCTIVE_OPERATION = re.compile(r"(?:^|[._:-])(?:delete|remove|erase|destroy|purge|wipe|terminate|drop)(?:$|[._:-])", re.I)


def external_action_risk(goal: str, capability: str | None, payload: Mapping[str, Any],
                         *, existing_risk: int = 2) -> int:
    """Escalate destructive intent/observed operations; supplied metadata cannot lower risk.

    Unknown external writes retain the ordinary exact-approval boundary. A
    destructive control is conservatively escalated even when its consequence
    cannot be inferred from the page label alone.
    """
    target = payload.get("target_element")
    name = str(target.get("name") or "") if isinstance(target, Mapping) else ""
    operation = str(payload.get("operation") or capability or "")
    destructive = (
        classify_task(goal).risk is RiskLevel.CRITICAL
        or bool(_DESTRUCTIVE_CONTROL.search(name))
        or bool(_DESTRUCTIVE_OPERATION.search(operation))
    )
    return max(existing_risk, 3 if destructive else 2)

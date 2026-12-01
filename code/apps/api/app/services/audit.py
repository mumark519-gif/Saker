from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(
    db: Session,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    resource: str = "",
    ip: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource=resource,
            ip=ip,
            meta=meta or {},
        )
    )

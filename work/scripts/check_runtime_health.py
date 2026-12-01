"""Operator probe for worker/scheduler heartbeats; exits nonzero on failure."""
from __future__ import annotations

import argparse
import os
from collections.abc import Sequence

from app.database import SessionLocal
from app.services.runtime_heartbeat import ROLES, container_instance_id, runtime_status


def check(db, roles: Sequence[str] = ROLES, *, instance_id: str | None = None) -> tuple[int, str]:
    report = runtime_status(db, instance_id=instance_id)
    states = [f"{role}={report['roles'][role]['status']}" for role in roles]
    return (0 if all(report["roles"][role]["status"] == "fresh" for role in roles) else 1,
            " ".join(states))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=ROLES, help="Check one service instead of both")
    parser.add_argument("--instance-id", help="Check one exact persisted runtime instance")
    parser.add_argument("--local-container", action="store_true", help="Check this container's configured identity")
    args = parser.parse_args()
    try:
        if args.local_container and (args.instance_id or os.environ.get("FALCON_RUNTIME_CONTAINER_IDENTITY") != "true"):
            raise ValueError("Local container identity is not configured or conflicts with an explicit ID")
        instance_id = container_instance_id() if args.local_container else args.instance_id
        with SessionLocal() as db:
            status, message = check(db, (args.role,) if args.role else ROLES, instance_id=instance_id)
    except Exception as exc:
        # Database errors can embed connection strings in their messages.
        print(f"runtime health check failed ({type(exc).__name__})")
        return 2
    print(message)
    return status


if __name__ == "__main__":
    raise SystemExit(main())

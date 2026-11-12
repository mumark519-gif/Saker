from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "api"
sys.path.insert(0, str(API_ROOT))

from app.agent.engine import run_agent_task  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.logging_setup import setup_logging  # noqa: E402
from app.models import AgentTask, AgentTaskStatus  # noqa: E402

setup_logging("INFO")
logger = logging.getLogger("kernel.worker")


async def poll_once() -> int:
    with SessionLocal() as db:
        task = (
            db.query(AgentTask)
            .filter(AgentTask.status == AgentTaskStatus.queued, AgentTask.cancel_requested.is_(False))
            .order_by(AgentTask.created_at.asc())
            .first()
        )
        if not task:
            return 0
        task_id = task.id
    await run_agent_task(SessionLocal(), task_id)
    return 1


def main() -> None:
    logger.info('{"event":"worker_start"}')
    while True:
        try:
            processed = asyncio.run(poll_once())
            time.sleep(1.0 if processed else 2.0)
        except KeyboardInterrupt:
            break
        except Exception:  # noqa: BLE001
            logger.exception("worker loop error")
            time.sleep(3.0)


if __name__ == "__main__":
    main()

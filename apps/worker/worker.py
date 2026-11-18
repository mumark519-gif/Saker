from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import time
import uuid
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "api"
sys.path.insert(0, str(API_ROOT))

from app.agent.engine import run_agent_task  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.logging_setup import setup_logging  # noqa: E402
from app.services.artifacts import cleanup_expired_artifacts  # noqa: E402
from app.services.automations_runner import fire_due_schedules  # noqa: E402
from app.services.sandbox_fleet import reclaim_idle  # noqa: E402
from app.services.queue import claim_next_task, heartbeat, recover_stale_leases  # noqa: E402

setup_logging("INFO")
logger = logging.getLogger("kernel.worker")

WORKER_ID = os.environ.get("KERNEL_WORKER_ID") or f"worker-{uuid.uuid4().hex[:10]}"
_shutdown = False


def _handle_signal(_signum, _frame) -> None:  # noqa: ANN001
    global _shutdown
    _shutdown = True
    logger.info('{"event":"worker_shutdown_requested","worker_id":"%s"}' % WORKER_ID)


async def process_one() -> int:
    settings = get_settings()
    with SessionLocal() as db:
        recover_stale_leases(db, max_attempts=settings.worker_max_attempts)
        task = claim_next_task(
            db,
            worker_id=WORKER_ID,
            lease_seconds=settings.worker_lease_seconds,
        )
        if not task:
            return 0
        task_id = task.id
        lease_owner = task.lease_owner or ""
        approve = bool((task.context or {}).get("approve_dangerous"))

    def beat() -> bool:
        with SessionLocal() as hb_db:
            return heartbeat(
                hb_db,
                task_id,
                worker_id=WORKER_ID,
                lease_owner=lease_owner,
                lease_seconds=settings.worker_lease_seconds,
            )

    with SessionLocal() as db:
        await run_agent_task(db, task_id, approve_dangerous=approve, heartbeat=beat)
    return 1


def main() -> None:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    settings = get_settings()
    logger.info('{"event":"worker_start","worker_id":"%s","cloud":true}' % WORKER_ID)
    ticks = 0
    while not _shutdown:
        try:
            processed = asyncio.run(process_one())
            ticks += 1
            if ticks % 30 == 0:
                removed = cleanup_expired_artifacts(max_age_days=14)
                if removed:
                    logger.info('{"event":"artifact_cleanup","removed":%s}' % removed)
            if ticks % 60 == 0:
                with SessionLocal() as db:
                    fired = fire_due_schedules(db, min_interval_seconds=3600)
                    if fired:
                        logger.info('{"event":"automations_schedule_fired","count":%s}' % len(fired))
                try:
                    reclaimed = reclaim_idle()
                    if reclaimed:
                        logger.info('{"event":"fleet_reclaim","count":%s}' % reclaimed)
                except Exception:  # noqa: BLE001
                    logger.exception("fleet reclaim failed")
            time.sleep(1.0 if processed else 2.0)
        except KeyboardInterrupt:
            break
        except Exception:  # noqa: BLE001
            logger.exception("worker loop error")
            time.sleep(3.0)
    logger.info('{"event":"worker_stopped","worker_id":"%s"}' % WORKER_ID)


if __name__ == "__main__":
    main()

"""Durable Saker worker. Run one or more replicas under ECS/Kubernetes/systemd."""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass

from app.database import SessionLocal
from app.services import push_service  # noqa: F401 - notifications made here also reach phones
from app.services.agent_loop import process_next as process_next_agent_run
from app.services.runtime_heartbeat import HeartbeatLoop, new_instance_id
from app.services.task_service import process_next
from app.services.work_core import process_next_work_run
from app.services.work_missions import reconcile_cancelled_run

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class WorkerCycle:
    progressed: bool
    errors: tuple[str, ...]


def run_worker_cycle() -> WorkerCycle:
    """Keep one dispatch failure from starving other canonical work queues."""
    progressed = False
    errors: list[str] = []
    for name, dispatch in (
        ("mission_cancellation", reconcile_cancelled_run),
        ("agent", process_next_agent_run),
        ("work", process_next_work_run),
        ("task", process_next),
    ):
        db = None
        failed = False
        try:
            db = SessionLocal()
            progressed = dispatch(db) is not None or progressed
        except Exception as exc:
            failed = True
            error_type = type(exc).__name__
            errors.append(error_type)
            # Exception messages may contain provider credentials or user data.
            logger.error("Worker %s dispatch failed (%s); retrying next cycle", name, error_type)
        finally:
            if db is not None:
                for operation in (("rollback", "close") if failed else ("close",)):
                    try:
                        getattr(db, operation)()
                    except Exception as exc:
                        error_type = type(exc).__name__
                        errors.append(error_type)
                        logger.error("Worker %s %s failed (%s)", name, operation, error_type)
    return WorkerCycle(progressed, tuple(errors))


def main(*, once: bool = False) -> int:
    instance_id = new_instance_id()
    cycles = 0
    ticker = HeartbeatLoop(SessionLocal, instance_id, "worker", cycles)
    ticker.start()
    from app.services import agent_browser

    browser_checked = 0.0
    try:
        while True:
            # Use the web server's browser (so the person and Saker share tabs) once it answers.
            if agent_browser._remote is None and time.monotonic() - browser_checked > 30:
                browser_checked = time.monotonic()
                agent_browser.connect_remote()
            ticker.update("busy", cycles)
            result = run_worker_cycle()
            cycles += 1
            if result.errors:
                ticker.update("error", cycles, error_type=result.errors[-1], immediate=True)
            else:
                ticker.update("idle", cycles, immediate=once)
            if once:
                return int(bool(result.errors))
            if not result.progressed or result.errors:
                time.sleep(1)
    finally:
        ticker.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Process Saker's durable work queues.")
    parser.add_argument("--once", action="store_true", help="Process one cycle and exit nonzero on dispatch errors.")
    args = parser.parse_args()
    raise SystemExit(main(once=args.once))

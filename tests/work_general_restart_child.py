"""Hard-stop a trusted general worker after its first durable verified step."""
import os
import sys

from app.database import SessionLocal
from app.models import WorkJob
from app.services import work_core

original = work_core._execute_step


def interrupted(db, job, step):
    completed = original(db, job, step)
    if completed and step.position == 0:
        os._exit(77)
    return completed


work_core._execute_step = interrupted
with SessionLocal() as db:
    work_core.run_job(db, db.get(WorkJob, sys.argv[1]))
raise SystemExit("Worker did not reach the expected checkpoint")

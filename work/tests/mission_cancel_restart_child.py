"""Hard-stop the cancellation request after the first durable Run stop."""
import os
import sys

from app.database import SessionLocal
from app.models import WorkMission
from app.services import work_missions

original = work_missions.cancel_job


def interrupted(db, job):
    original(db, job)
    os._exit(77)  # No finally block, graceful request exit, or DB cleanup.


work_missions.cancel_job = interrupted
with SessionLocal() as db:
    mission = db.get(WorkMission, sys.argv[1])
    work_missions.set_status(db, mission.username, mission.id, "cancelled")
raise SystemExit("Cancellation did not reach the expected interruption")

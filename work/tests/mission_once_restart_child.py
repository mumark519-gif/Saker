"""Stop the canonical scheduler after Run commit, before Mission advancement."""
import os
import sys
from datetime import datetime

from test_work_core import _verified_plan

from app.database import SessionLocal
from app.models import WorkMission
from app.services import work_core
from scripts import scheduler

work_core.planner.create = _verified_plan
original = scheduler.trigger_run


def interrupted(*args, **kwargs):
    original(*args, **kwargs)
    os._exit(77)  # Deliberately bypass finally, session cleanup and graceful exit.


scheduler.trigger_run = interrupted
with SessionLocal() as db:
    mission = db.get(WorkMission, sys.argv[1])
    scheduler._schedule_mission(db, mission, datetime.fromisoformat(sys.argv[2]))
raise SystemExit("Scheduler did not reach the expected durable fault window")

"""Disposable local UI test server. Never uses the developer database or live market APIs.

Run from the repository root: python tests/finance_preview_server.py
The account below exists only in this process's freshly created test database.
"""

import argparse
import runpy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision-fixture", action="store_true", help="Seed a controlled waiting Run; never execute its external action")
    parser.add_argument("--proof-fixture", action="store_true", help="Execute a controlled internal Run through the canonical completion gate")
    parser.add_argument("--history-fixture", action="store_true", help="Seed 30 unverified Runs for controlled history paging acceptance")
    parser.add_argument("--overview-fixture", action="store_true", help="Seed old blocked Runs behind 105 cancelled records; never execute them")
    parser.add_argument("--port", type=int, default=8000, help="Local fixture listener port")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    # Reuse the test suite's isolated storage and credential suppression.
    runpy.run_path(str(root / "tests" / "conftest.py"))
    from app.api import finance, finance_watchlists
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine
    from app.finance import monitoring, workflow
    from app.main import app
    from app.models import Project, User

    provider_factory = runpy.run_path(str(root / "tests" / "test_finance_workflow.py"))["_provider"]
    for module in (finance, finance_watchlists, workflow, monitoring):
        module.create_finance_data_provider = provider_factory
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(User(username="finance-preview", email="finance-preview@example.test",
                    password=hash_password("Preview-only-password-2026"), email_verified=1))
        db.commit()
    if args.decision_fixture:
        from app.services import work_core
        approval_plan = runpy.run_path(str(root / "tests" / "test_work_core.py"))["_approval_plan"]
        original = work_core.planner.create
        try:
            work_core.planner.create = approval_plan
            with SessionLocal() as db:
                hub = Project(id=uuid4().hex, username="finance-preview", name="Decision inbox acceptance")
                db.add(hub)
                db.commit()
                job = work_core.create_job(db, "finance-preview", hub.id, "Review a controlled project update.")
                work_core.run_job(db, job)
                if job.status != "waiting_approval":
                    raise RuntimeError("Controlled Decision fixture failed to stop for review")
        finally:
            work_core.planner.create = original
    if args.proof_fixture:
        from app.services import work_core
        from app.services.work_proof import completion_proof_available
        verified_plan = runpy.run_path(str(root / "tests" / "test_work_core.py"))["_verified_plan"]
        original = work_core.planner.create
        try:
            work_core.planner.create = verified_plan
            with SessionLocal() as db:
                hub = Project(id=uuid4().hex, username="finance-preview", name="Proof library acceptance")
                db.add(hub)
                db.commit()
                job = work_core.create_job(db, "finance-preview", hub.id, "Prepare a controlled verified project summary.")
                work_core.run_job(db, job)
                if not completion_proof_available(db, job):
                    raise RuntimeError("Controlled Proof fixture did not pass the canonical completion gate")
        finally:
            work_core.planner.create = original
    if args.history_fixture:
        from app.models import WorkJob, WorkMission, WorkMissionRun
        with SessionLocal() as db:
            hub = Project(id=uuid4().hex, username="finance-preview", name="History acceptance")
            mission = WorkMission(id=uuid4().hex, username="finance-preview", project_id=hub.id,
                                  title="Thirty Run history acceptance", objective="Inspect controlled unverified history",
                                  status="paused", success_criteria_json=[{"type": "run_verified"}], policy_json={})
            db.add_all([hub, mission])
            moment = datetime.now(timezone.utc)
            for index in range(30):
                job = WorkJob(id=uuid4().hex, username="finance-preview", project_id=hub.id,
                              title=f"History fixture Run {index:02}", goal="Controlled history inspection only",
                              status="cancelled")
                db.add(job)
                db.add(WorkMissionRun(id=uuid4().hex, mission_id=mission.id, job_id=job.id,
                                     username="finance-preview", trigger_key=f"fixture-{index}",
                                     created_at=moment + timedelta(seconds=index)))
            db.commit()
    if args.overview_fixture:
        from app.models import WorkJob, WorkMission
        with SessionLocal() as db:
            hub = Project(id=uuid4().hex, username="finance-preview", name="Account overview acceptance")
            db.add(hub)
            db.flush()
            moment = datetime.now(timezone.utc)
            for index in range(7):
                db.add(WorkJob(id=uuid4().hex, username="finance-preview", project_id=hub.id,
                              title=f"Overview fixture blocked Run {index}", goal="Controlled discovery only; do not execute",
                              status="blocked", updated_at=moment-timedelta(days=2)))
                due = moment + timedelta(hours=index+1)
                db.add(WorkMission(id=uuid4().hex, username="finance-preview", project_id=hub.id,
                                   title=f"Overview fixture evaluation {index}", objective="Controlled overview inspection only",
                                   status="active", next_run_at=due, success_criteria_json=[{"type": "run_verified"}],
                                   policy_json={"run_once_at": due.isoformat()}))
            for index in range(105):
                db.add(WorkJob(id=uuid4().hex, username="finance-preview", project_id=hub.id,
                              title=f"Overview cancelled fixture {index}", goal="Controlled historical record only",
                              status="cancelled", updated_at=moment))
            db.commit()
    print("Disposable finance UI fixture server. Market prices are test data, not live quotes.")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()

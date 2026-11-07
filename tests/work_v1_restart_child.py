"""Separate-process helper for the V1 hard-interruption acceptance test."""

import json
import os
import sys
from types import SimpleNamespace

from app.database import SessionLocal
from app.models import WorkJob
from app.services import work_kernel_v1


def _fix(_goal, _prompt, **_kwargs):
    return json.dumps({"title": "Correct answer", "changes": [
        {"operation": "edit", "path": "app.py", "content": "def answer():\n    return 2\n"},
    ]}), SimpleNamespace(provider="test", model="coding-test")


def main() -> None:
    work_kernel_v1.model_router.generate_with_meta = _fix
    original = work_kernel_v1._advance

    def interrupt_after_apply(db, job, phase, **kwargs):
        if phase == "worker_test":
            os._exit(77)  # Hard process death; no finally block or graceful DB cleanup.
        return original(db, job, phase, **kwargs)

    work_kernel_v1._advance = interrupt_after_apply
    with SessionLocal() as db:
        job = db.get(WorkJob, sys.argv[1])
        if job is None:
            os._exit(78)
        work_kernel_v1.run_coding_job(db, job)
    os._exit(79)  # Reaching normal completion means the expected interruption did not occur.


if __name__ == "__main__":
    main()

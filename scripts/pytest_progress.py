"""Opt-in process-interruption evidence for the canonical pytest runner.

Load with ``-p scripts.pytest_progress --falcon-progress <new-path.jsonl>``.
This journal supplements, never replaces, JUnit and pytest's terminal result.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest


def pytest_addoption(parser):
    parser.addoption("--falcon-progress", metavar="NEW_JSONL_PATH", help="Flush test lifecycle events to a new journal")


def pytest_configure(config):
    target = config.getoption("--falcon-progress")
    if not target:
        return
    try:
        stream = Path(target).open("x", encoding="utf-8")
    except OSError as exc:
        raise pytest.UsageError("Cannot create progress journal; use a new file in an existing writable directory.") from exc
    config.add_cleanup(stream.close)
    journal = ProgressJournal(stream)
    config.pluginmanager.register(journal, "falcon_progress_journal")
    journal.record("run_started", pid=os.getpid())


class ProgressJournal:
    def __init__(self, stream):
        self.stream = stream

    def record(self, event, **fields):
        self.stream.write(json.dumps({"event": event, "at": datetime.now(timezone.utc).isoformat(), **fields}) + "\n")
        # Survives abrupt termination of the Python process; not a power-loss or
        # remote object-storage durability guarantee.
        self.stream.flush()

    @staticmethod
    def case(nodeid):
        # Parameters can contain credentials or user data. Keep only the source
        # location and an opaque identity for correlation, never their values.
        return {"test": nodeid.split("[", 1)[0], "case_id": hashlib.sha256(nodeid.encode()).hexdigest()}

    def pytest_collection_finish(self, session):
        self.record("collection_finished", collected=len(session.items))

    def pytest_runtest_logstart(self, nodeid, location):
        self.record("test_started", **self.case(nodeid))

    def pytest_runtest_logreport(self, report):
        self.record("test_phase", **self.case(report.nodeid), phase=report.when,
                    outcome=report.outcome, duration_seconds=report.duration)

    def pytest_sessionfinish(self, session, exitstatus):
        self.record("run_finished", exit_code=int(exitstatus), failed=session.testsfailed,
                    collected=session.testscollected)

"""Run one canonical worker cycle against the explicitly named disposable UI fixture.

Controlled model responses are test evidence, never live-provider acceptance.
No developer database, stored credentials, or production worker is modified.
"""
from __future__ import annotations

import argparse
import json
import os
import runpy
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

REPOSITORY = Path(__file__).resolve().parents[1]
PREVIEW_PARENT = REPOSITORY / ".test-tmp"


def validate_preview_root(value: str) -> Path:
    path = Path(value).resolve(strict=True)
    if path.parent != PREVIEW_PARENT.resolve() or not path.name.startswith("falcon-tests-"):
        raise ValueError("Only an explicitly named disposable Falcon fixture is allowed")
    database = path / "falcon.db"
    if database.is_symlink() or not database.is_file():
        raise ValueError("Disposable preview database is missing")
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
        users = connection.execute("SELECT username FROM users").fetchall()
        if ("finance-preview",) not in users:
            raise ValueError("Database is not the isolated preview account")
        # Other login-only UI fixtures may coexist. Never dispatch their work.
        for table in ("work_jobs", "agent_tasks"):
            owners = connection.execute(f"SELECT DISTINCT username FROM {table}").fetchall()
            if any(owner != ("finance-preview",) for owner in owners):
                raise ValueError("Preview worker cannot process another account's work")
    return path


def controlled_generation(_task, prompt, *_args, **_kwargs):
    if '"sheets"' in prompt:
        content = json.dumps({"sheets": [{"title": "Summary", "rows": [
            ["Metric", "Value"], ["Supplied total", 42],
        ]}]})
    else:
        content = "# Controlled browser acceptance\n\nThe supplied total is 42. This is fixture model output, not investment research."
    return content, SimpleNamespace(provider="controlled-ui-fixture", model="fixture")


def main(value: str) -> int:
    path = validate_preview_root(value)
    sys.path.insert(0, str(REPOSITORY))
    # Establish the same isolated settings and suppress credentials before imports.
    runpy.run_path(str(REPOSITORY / "tests" / "conftest.py"))
    os.environ["DATABASE_URL"] = "sqlite:///" + (path / "falcon.db").as_posix()
    os.environ["FILE_STORAGE_PATH"] = str(path / "uploads")
    os.environ["FALCON_VECTOR_PATH"] = str(path / "chroma")
    from app.services import work_core
    from scripts.worker import main as worker_main

    work_core.model_router.generate_with_meta = controlled_generation
    print("One canonical worker cycle: disposable account, controlled model responses, no live providers.")
    return worker_main(once=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", help="Exact fixture directory from finance_preview_server")
    raise SystemExit(main(parser.parse_args().root))

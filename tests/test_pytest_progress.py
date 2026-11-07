"""Exercise real pytest subprocess termination without importing the application."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def invoke(source, journal):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "scripts.pytest_progress",
         "--falcon-progress", str(journal), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )


def events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_progress_journal_records_real_failure_without_captured_output_or_parameters(tmp_path):
    source = tmp_path / "test_progress_fixture.py"
    source.write_text(
        "import pytest\n@pytest.mark.parametrize('value', ['fixture-private-parameter'])\n"
        "def test_failure(value):\n    print('fixture-private-output')\n    assert False\n",
        encoding="utf-8",
    )
    journal = tmp_path / "progress.jsonl"
    result = invoke(source, journal)
    assert result.returncode == 1
    rows = events(journal)
    assert rows[0]["event"] == "run_started"
    assert any(row["event"] == "test_phase" and row["phase"] == "call" and row["outcome"] == "failed" for row in rows)
    assert rows[-1]["event"] == "run_finished"
    assert rows[-1]["exit_code"] == 1
    assert "fixture-private-parameter" not in journal.read_text(encoding="utf-8")
    assert "fixture-private-output" not in journal.read_text(encoding="utf-8")
    assert all(len(row["case_id"]) == 64 for row in rows if "case_id" in row)


def test_progress_journal_retains_prior_phases_without_inventing_completion_after_process_death(tmp_path):
    source = tmp_path / "test_progress_fixture.py"
    source.write_text("import os\ndef test_first():\n    assert True\ndef test_dies():\n    os._exit(17)\n", encoding="utf-8")
    journal = tmp_path / "interrupted.jsonl"
    assert invoke(source, journal).returncode == 17
    rows = events(journal)
    assert any(row["event"] == "test_phase" and row["test"].endswith("::test_first")
               and row["phase"] == "call" and row["outcome"] == "passed" for row in rows)
    assert rows[-1]["test"].endswith("::test_dies")
    assert not any(row["event"] == "run_finished" for row in rows)


def test_progress_journal_never_overwrites_existing_evidence(tmp_path):
    source = tmp_path / "test_progress_fixture.py"
    source.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    journal = tmp_path / "existing.jsonl"
    journal.write_text("preserved evidence\n", encoding="utf-8")
    assert invoke(source, journal).returncode == 4
    assert journal.read_text(encoding="utf-8") == "preserved evidence\n"

"""Saker Care: when an approved idea's task ends, the person hears how it went (done just as they approved it, done
with a difference and what it was, or not finished) on the idea card and in a notification."""
from __future__ import annotations

import pytest
from test_care_approved_as_shown import _seed
from test_media_editing import FakeModel

from app.services import agent_loop, care


def _approve_and_run(client, monkeypatch, answer: str):
    headers, project, idea_id, _ = _seed(client)
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[{"type": "text", "text": answer}]]))
    job_id = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers).json()["job_id"]
    job = client.post(f"/work/jobs/{job_id}/run", headers=headers).json()
    assert job["status"] == "completed", job.get("error")
    [idea] = [i for i in client.get(f"/work/care/ideas?project_id={project['id']}", headers=headers).json() if i["id"] == idea_id]
    notes = [n for n in client.get("/notifications", headers=headers).json()["notifications"] if n.get("work_job_id") == job_id]
    return idea, notes


def test_done_just_as_approved(client, monkeypatch):
    idea, notes = _approve_and_run(client, monkeypatch,
                                   "Changed the button to “Get a fresh-bread quote in 2 minutes”.\n\n**Matches what you approved.**")
    assert idea["result"]["done"]["state"] == "matches" and "differs" not in idea["result"]["done"]
    [note] = notes
    assert note["title"] == "Done for Bakery site: Clearer order button"
    assert note["message"] == "Done just as you approved it."


def test_done_with_a_difference_says_what_and_why(client, monkeypatch):
    idea, notes = _approve_and_run(client, monkeypatch, (
        "Updated the home page button.\n"
        "Differs from what you approved: the theme caps buttons at 32 characters, so it reads "
        "“Get a bread quote in 2 min”."))
    done = idea["result"]["done"]
    assert done["state"] == "differs" and done["differs"].startswith("the theme caps buttons at 32 characters")
    [note] = notes
    assert note["title"] == "Done for Bakery site, with a difference"
    assert note["message"].startswith("Clearer order button. the theme caps buttons")


def test_a_task_that_doesnt_say_is_just_done(client, monkeypatch):
    idea, notes = _approve_and_run(client, monkeypatch, "All set, the button is live.")
    assert idea["result"]["done"]["state"] == "done"
    assert notes[0]["message"] == "Done. Open it to check the result."


def test_a_task_that_stops_tells_the_person(client, monkeypatch):
    headers, project, idea_id, _ = _seed(client)

    def broken(*_a, **_k):
        raise RuntimeError("model went away")

    monkeypatch.setattr(agent_loop, "call_model", broken)
    job_id = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers).json()["job_id"]
    agent_loop._run_safely(job_id)
    [idea] = [i for i in client.get(f"/work/care/ideas?project_id={project['id']}", headers=headers).json() if i["id"] == idea_id]
    assert idea["result"]["done"]["state"] == "failed"
    [note] = [n for n in client.get("/notifications", headers=headers).json()["notifications"] if n.get("work_job_id") == job_id]
    assert note["title"].startswith("Couldn't finish for Bakery site") and "reply to try again" in note["message"]


def test_ordinary_tasks_are_left_alone(client, monkeypatch):
    from test_saker_care import _setup

    headers, project = _setup(client)
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[{"type": "text", "text": "Matches what you approved."}]]))
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Write a haiku"})
    if job.status_code >= 400:
        pytest.skip(job.text)
    ran = client.post(f"/work/jobs/{job.json()['id']}/run", headers=headers).json()
    assert ran["status"] == "completed"
    notes = client.get("/notifications", headers=headers).json()["notifications"]
    assert not [n for n in notes if n["kind"] in {"care_done", "care_differs"}]


@pytest.mark.parametrize(("answer", "expected"), [
    ("Done.\n> Matches what you approved.", (True, "")),
    ("Done.\nmatches what you approved", (True, "")),
    ("Done.\n— Differs from what you approved — the logo was too wide.", (False, "the logo was too wide.")),
    ("Differs from what you approved:", (False, "Saker changed something. Open the task to see what and why.")),
    ("I'll end with Matches what you approved.\nThen I did more.\nAnd more.\nAnd more.\nAnd more.", (None, "")),
    ("", (None, "")),
])
def test_reading_the_closing_line(answer, expected):
    assert care._done_line(answer) == expected

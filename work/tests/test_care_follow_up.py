"""Saker Care: one tap after an approved idea's task ends. A result that came out different can be made to match what
the person approved (a task that changes only what differs) or kept as it is; a task that stopped (or that the person
stopped) can be tried again. Guards: one follow-up at a time, three at most, nothing for undone or new ideas."""
from __future__ import annotations

from test_care_approved_as_shown import _seed
from test_media_editing import FakeModel

from app.services import agent_loop, care

DIFF = "Differs from what you approved: the theme caps buttons at 32 characters, so it reads “Get a bread quote in 2 min”."


def _idea(client, headers, project, idea_id):
    return next(i for i in client.get(f"/work/care/ideas?project_id={project['id']}", headers=headers).json() if i["id"] == idea_id)


def _run(client, monkeypatch, headers, job_id, answer):
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[{"type": "text", "text": answer}]]))
    ran = client.post(f"/work/jobs/{job_id}/run", headers=headers).json()
    assert ran["status"] == "completed", ran.get("error")


def _differs(client, monkeypatch):
    headers, project, idea_id, _ = _seed(client)
    job_id = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers).json()["job_id"]
    _run(client, monkeypatch, headers, job_id, f"Updated the button.\n{DIFF}")
    return headers, project, idea_id, job_id


def test_make_it_match_starts_a_task_for_only_what_differs(client, monkeypatch):
    headers, project, idea_id, first_job = _differs(client, monkeypatch)
    r = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "match"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["job_id"] and body["job_id"] != first_job
    assert body["result"]["done"]["state"] == "working" and body["result"]["done"]["kind"] == "match"
    assert body["result"]["follow_ups"] == 1

    job = client.get(f"/work/jobs/{body['job_id']}", headers=headers).json()
    assert job["title"].startswith("Make it match:")
    goal = job["goal"]
    assert "the theme caps buttons at 32 characters" in goal  # what differed
    assert "<approved>" in goal and "change only what differs" in goal and care.MATCHES in goal

    # While it runs, a second tap is refused; when it ends matching, the card says so.
    again = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "match"})
    assert again.status_code == 409 and "already on it" in again.json()["detail"]
    _run(client, monkeypatch, headers, body["job_id"], "Shortened the theme limit and set the text.\nMatches what you approved.")
    idea = _idea(client, headers, project, idea_id)
    assert idea["result"]["done"]["state"] == "matches" and idea["job_id"] == body["job_id"]
    notes = [n for n in client.get("/notifications", headers=headers).json()["notifications"] if n.get("work_job_id") == body["job_id"]]
    assert [n["message"] for n in notes] == ["Done just as you approved it."]


def test_keep_it_as_it_is_settles_the_difference(client, monkeypatch):
    headers, project, idea_id, _ = _differs(client, monkeypatch)
    r = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "keep"})
    assert r.status_code == 200, r.text
    done = _idea(client, headers, project, idea_id)["result"]["done"]
    assert done["state"] == "differs" and done["kept"] is True and done["differs"].startswith("the theme caps")
    # "Try again" only follows a stop, and unknown choices are refused.
    assert client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "retry"}).status_code == 409
    assert client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "redo"}).status_code == 422


def test_a_stopped_task_can_be_tried_again_with_the_approved_version(client, monkeypatch):
    headers, project, idea_id, _ = _seed(client)
    job_id = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers).json()["job_id"]
    # The person stops it before it runs: the card offers to try again, without a notification.
    assert client.post(f"/work/jobs/{job_id}/cancel", headers=headers).status_code == 200
    done = _idea(client, headers, project, idea_id)["result"]["done"]
    assert done == {**done, "state": "failed", "stopped": True}
    assert not [n for n in client.get("/notifications", headers=headers).json()["notifications"] if n.get("work_job_id") == job_id]

    r = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "retry"})
    assert r.status_code == 200, r.text
    retry = client.get(f"/work/jobs/{r.json()['job_id']}", headers=headers).json()
    assert "<approved>" in retry["goal"] and retry["title"] == _idea(client, headers, project, idea_id)["title"]
    assert client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "match"}).status_code == 409


def test_follow_ups_stop_after_three_tries_and_never_touch_undone_ideas(client, monkeypatch):
    headers, project, idea_id, _ = _differs(client, monkeypatch)
    for n in range(care.MAX_FOLLOW_UPS):
        r = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "match"})
        assert r.status_code == 200, (n, r.text)
        _run(client, monkeypatch, headers, r.json()["job_id"], f"Tried.\n{DIFF}")
    last = client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=headers, json={"kind": "match"})
    assert last.status_code == 409 and "tried 3 times" in last.json()["detail"]

    # Another person can't reach it, and an idea that was never done has nothing to follow up.
    from auth_support import _auth
    _, other = _auth(client)
    assert client.post(f"/work/care/ideas/{idea_id}/follow-up", headers=other, json={"kind": "keep"}).status_code == 404
    headers2, project2, new_idea, _ = _seed(client)
    assert client.post(f"/work/care/ideas/{new_idea}/follow-up", headers=headers2, json={"kind": "keep"}).status_code == 409

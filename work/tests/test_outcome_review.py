"""Only work that does what was asked is charged: reviewer verdict and the person's own answer."""
import json
from datetime import datetime, timedelta, timezone

from auth_support import _auth
from test_work_core import _project, _verified_plan

from app.database import SessionLocal
from app.intelligence.planning import ExecutionPlan, PlanStep
from app.models import WorkJob
from app.services import outcome_review, work_core

GOAL = "Prepare a verified project summary."


def _run(client, headers, project_id):
    job = client.post("/work/jobs", headers=headers, json={"project_id": project_id, "goal": GOAL}).json()
    return client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()


def test_reviewer_pass_is_charged_and_shown_on_receipt(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert job["criterion"]["outcome_review"]["status"] == "passed"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 1


def test_reviewer_gaps_are_not_charged(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    verdict = '{"meets_request": false, "missing": ["The summary skips the budget section"], "summary": "Partly done."}'
    monkeypatch.setattr(work_core, "_review_generate", lambda db, job, prompt: (verdict, None))
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    review = job["criterion"]["outcome_review"]
    assert job["status"] == "completed" and review["status"] == "gaps"
    assert review["missing"] == ["The summary skips the budget section"]
    usage = client.get("/work/usage", headers=headers).json()
    assert usage["verified"] == 0 and usage["not_charged"] == 1
    # The person can still accept it, and then it counts.
    accepted = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True}).json()
    assert accepted["criterion"]["user_review"]["verdict"] == "accepted"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 1


def test_reviewer_failure_means_no_charge(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)

    def broken(db, job, prompt):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(work_core, "_review_generate", broken)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert job["criterion"]["outcome_review"]["status"] == "unavailable"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 0


def test_person_can_reject_within_three_days(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    res = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": False, "note": "Wrong project"})
    assert res.status_code == 200 and res.json()["criterion"]["user_review"]["verdict"] == "rejected"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 0
    with SessionLocal() as db:
        db.get(WorkJob, job["id"]).completed_at = datetime.now(timezone.utc) - timedelta(days=4)
        db.commit()
    late = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True})
    assert late.status_code == 409


def test_unfinished_jobs_cannot_be_accepted(client, monkeypatch):
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": GOAL}).json()
    assert client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True}).status_code == 409


def test_verdict_parsing_is_strict():
    assert outcome_review._parse('{"meets_request": true, "missing": []}')["meets_request"] is True
    # "true" with listed gaps is treated as not met.
    assert outcome_review._parse('{"meets_request": true, "missing": ["x"]}')["meets_request"] is False
    for bad in ("", "yes", '{"meets_request": "yes"}'):
        try:
            outcome_review._parse(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def _agent_plan(goal, *_args, **_kwargs):
    understand = PlanStep(id="understand", action="Understand", kind="reasoning")
    analyse = PlanStep(id="analyse", action="Analyse", kind="agent", agent="general", depends_on=["understand"])
    verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=["analyse"])
    finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=["verify"])
    return ExecutionPlan(id="plan", goal=goal, steps=[understand, analyse, verify, finish], success_criteria=["verified"])


class _Route:
    provider, model = "test", "test"


def test_saker_fixes_gaps_once_then_rechecks(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _agent_plan)
    verdicts = iter([
        '{"meets_request": false, "missing": ["Add the timeline"], "summary": "Partly done."}',
        '{"meets_request": true, "missing": [], "summary": "Now complete."}',
    ])
    prompts = []
    monkeypatch.setattr(work_core, "_review_generate", lambda db, job, prompt: (next(verdicts), None))
    def spy(db, job, prompt, **kwargs):
        prompts.append(prompt)
        return ("Summary with the timeline." if "THIS IS A FIX" in prompt else "Summary."), _Route()

    monkeypatch.setattr(work_core, "_budgeted_generate", spy)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed", job.get("error")
    assert job["criterion"]["outcome_review"]["status"] == "passed"
    repairs = [s for s in job["steps"] if (s.get("input") or {}).get("repair")]
    assert len(repairs) == 1 and repairs[0]["input"]["repair"]["missing"] == ["Add the timeline"]
    assert any("THIS IS A FIX" in p and "Add the timeline" in p for p in prompts)
    assert job["proof_available"] is True
    assert client.get("/work/usage", headers=headers).json()["verified"] == 1


def test_only_one_fix_attempt(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _agent_plan)
    monkeypatch.setattr(work_core, "_budgeted_generate", lambda db, job, prompt, **k: ("Summary.", _Route()))
    verdict = '{"meets_request": false, "missing": ["Still missing X"], "summary": "No."}'
    monkeypatch.setattr(work_core, "_review_generate", lambda db, job, prompt: (verdict, None))
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert len([s for s in job["steps"] if (s.get("input") or {}).get("repair")]) == 1
    assert client.get("/work/usage", headers=headers).json()["verified"] == 0


REAL_THINK = work_core._think_first


def test_thinks_first_then_works_and_reviews_against_the_checklist(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _agent_plan)
    monkeypatch.setattr(work_core, "_think_first", REAL_THINK)
    brief = {"understanding": "A summary for the board.", "requirements": ["Mention the budget", "Under 200 words"],
             "assumptions": ["The board means the investors"], "approach": "Summarize the evidence.", "risks": []}
    prompts = []

    def generate(db, job, prompt, **kwargs):
        prompts.append(prompt)
        if "think it through" in prompt:
            return json.dumps(brief), _Route()
        return "A short summary that mentions the budget.", _Route()

    seen_review = []

    def review(db, job, prompt):
        seen_review.append(prompt)
        return json.dumps({"meets_request": True, "missing": [], "summary": "Done.",
                           "requirements": [{"text": "Mention the budget", "met": True},
                                            {"text": "Under 200 words", "met": True}]}), None

    monkeypatch.setattr(work_core, "_budgeted_generate", generate)
    monkeypatch.setattr(work_core, "_review_generate", review)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed", job.get("error")
    reasoning = next(s for s in job["steps"] if s["kind"] == "reasoning")
    assert reasoning["result"]["brief"]["requirements"] == brief["requirements"]
    work_prompt = next(p for p in prompts if "think it through" not in p)
    assert "REQUIREMENTS CHECKLIST" in work_prompt and "Mention the budget" in work_prompt
    assert "Under 200 words" in seen_review[0]
    assert [r["met"] for r in job["criterion"]["outcome_review"]["requirements"]] == [True, True]


def test_unmet_requirement_is_a_gap_even_if_reviewer_says_yes():
    out = outcome_review._parse(json.dumps({
        "meets_request": True, "missing": [],
        "requirements": [{"text": "Mention the budget", "met": True}, {"text": "Under 200 words", "met": False}]}),
        ["Mention the budget", "Under 200 words"])
    assert out["meets_request"] is False and out["missing"] == ["Not shown: Under 200 words"]
    # Reworded items fall back to position.
    out = outcome_review._parse(json.dumps({
        "meets_request": True, "missing": [],
        "requirements": [{"text": "mentions budget", "met": True}, {"text": "short", "met": True}]}),
        ["Mention the budget", "Under 200 words"])
    assert out["meets_request"] is True


def test_brief_failure_never_stops_the_task(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _agent_plan)
    monkeypatch.setattr(work_core, "_think_first", REAL_THINK)
    monkeypatch.setattr(work_core, "_budgeted_generate",
                        lambda db, job, prompt, **k: ("not json", _Route()) if "think it through" in prompt
                        else ("Summary.", _Route()))
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert "brief" not in next(s for s in job["steps"] if s["kind"] == "reasoning")["result"]

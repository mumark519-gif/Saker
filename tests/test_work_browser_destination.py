"""A reviewed browser control cannot carry approval to another destination."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from billing_support import paid_auth as _auth
from fastapi import HTTPException
from test_work_core import _browser_action_plan, _project

from app.models import WorkApproval, WorkJob, WorkSession, WorkStep
from app.services import interactive_browser, work_core


def _waiting_browser(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _browser_action_plan)
    calls = []

    def interactive(session, action_type, **kwargs):
        calls.append((action_type, session.current_url, kwargs))
        clicked = action_type == "click"
        page = {
            "url": kwargs.get("url") or session.current_url,
            "title": "Checkout", "text": "Order confirmed" if clicked else "Buy now",
            "accessibility": 'status "Order confirmed"' if clicked else 'button "Buy now"',
            "elements": [{"ref": "e0", "tag": "button", "role": "button", "name": "Buy now",
                          "type": "submit", "disabled": False, "visible": True}],
        }
        session.current_url = page["url"]
        session.page_json = page
        session.text_excerpt = page["text"]
        return page

    monkeypatch.setattr(work_core.interactive_browser, "execute", interactive)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Click Buy now on https://example.com/checkout",
    }).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    return job, headers, waiting["steps"][1], waiting["approvals"][0], calls


def test_browser_decision_persists_reviewed_destination(client, monkeypatch):
    _, _, step, _, _ = _waiting_browser(client, monkeypatch)
    assert step["input"]["target_url"] == "https://example.com/checkout"


@pytest.mark.parametrize("changed", ["https://example.org/checkout", "https://example.com/other-account"])
def test_changed_session_destination_cannot_use_old_approval(client, monkeypatch, db_session, changed):
    job, headers, step, approval, calls = _waiting_browser(client, monkeypatch)
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
                          json={"scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    session = db_session.get(WorkSession, step["input"]["session_id"])
    session.current_url = changed
    db_session.commit()
    response = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert response.status_code == 200, response.text
    assert not any(action == "click" for action, _, _ in calls)
    assert response.json()["status"] == "blocked"
    assert response.json()["proof_available"] is False
    assert "destination" in response.json()["steps"][1]["error"].lower()


def test_legacy_review_without_destination_cannot_execute(client, monkeypatch, db_session):
    job, headers, step, approval, calls = _waiting_browser(client, monkeypatch)
    persisted_step = db_session.get(WorkStep, step["id"])
    legacy_input = dict(persisted_step.input_json)
    legacy_input.pop("target_url")
    persisted_step.input_json = legacy_input
    persisted_approval = db_session.get(WorkApproval, approval["id"])
    persisted_job = db_session.get(WorkJob, job["id"])
    persisted_approval.scope_hash = work_core._scope_hash(persisted_job, persisted_step)
    db_session.commit()
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
                          json={"scope_hash": persisted_approval.scope_hash})
    assert granted.status_code == 200, granted.text
    result = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert result["status"] == "blocked" and result["proof_available"] is False
    assert not any(action == "click" for action, _, _ in calls)
    assert "destination" in result["steps"][1]["error"].lower()


def test_changed_form_or_authentication_context_cannot_use_old_approval(client, monkeypatch, db_session):
    job, headers, step, approval, calls = _waiting_browser(client, monkeypatch)
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
                          json={"scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    session = db_session.get(WorkSession, step["input"]["session_id"])
    session.browser_state_encrypted = "changed-encrypted-form-and-authentication-state"
    db_session.commit()
    result = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert result["status"] == "blocked" and result["proof_available"] is False
    assert not any(action == "click" for action, _, _ in calls)
    assert "context" in result["steps"][1]["error"].lower()


def test_redirect_cannot_restore_fields_or_click_on_unreviewed_destination(monkeypatch):
    observed = []
    page = SimpleNamespace(
        url="https://example.org/unreviewed", on=lambda *args: None,
        set_default_timeout=lambda *args: None, set_default_navigation_timeout=lambda *args: None,
        goto=lambda *args, **kwargs: observed.append("navigate"),
    )
    context = SimpleNamespace(route=lambda *args: None, new_page=lambda: page)
    browser = SimpleNamespace(new_context=lambda **kwargs: context, close=lambda: observed.append("close"))
    runtime = SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser))
    monkeypatch.setattr(interactive_browser, "_browser_runtime", lambda: nullcontext(runtime))
    monkeypatch.setattr(interactive_browser, "_safe_url", lambda value: value)
    monkeypatch.setattr(interactive_browser, "_state", lambda session: None)
    monkeypatch.setattr(interactive_browser, "_state_payload", lambda session: {})
    monkeypatch.setattr(interactive_browser, "_field_state", lambda session: [])
    monkeypatch.setattr(interactive_browser, "_annotate", lambda page: observed.append("annotate"))
    monkeypatch.setattr(interactive_browser, "_restore_fields", lambda *args: observed.append("restore"))
    session = SimpleNamespace(current_url="https://example.com/checkout")
    with pytest.raises(HTTPException) as rejected:
        interactive_browser.execute(session, "click", ref="e0", expected_url=session.current_url)
    assert rejected.value.status_code == 409
    assert observed == ["navigate", "close"]


def test_executor_rechecks_context_before_decryption_or_browser_launch(monkeypatch):
    def forbidden(*args):
        pytest.fail("Changed context must not decrypt or launch a browser")
    monkeypatch.setattr(interactive_browser, "_safe_url", lambda value: value)
    monkeypatch.setattr(interactive_browser, "_state_payload", forbidden)
    monkeypatch.setattr(interactive_browser, "_browser_runtime", forbidden)
    session = SimpleNamespace(current_url="https://example.com/checkout", browser_state_encrypted="changed")
    with pytest.raises(HTTPException) as rejected:
        interactive_browser.execute(session, "click", expected_context_digest="old-reviewed-digest")
    assert rejected.value.status_code == 409

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from billing_support import grant_paid_code
from fastapi import HTTPException
from test_finance_api import _auth as _register_auth

from app.api import work as work_api
from app.models import WorkAction, WorkSession
from app.services import interactive_browser, work_browser


def _auth(client):
    username, headers = _register_auth(client)
    grant_paid_code(client, headers)
    return username, headers


def test_interactive_browser_deadline_clamps_waits_and_rejects_expired_run():
    future = datetime.now(timezone.utc) + timedelta(seconds=2)
    assert 1 <= interactive_browser._deadline_ms(future, 30_000) <= 2_000
    with pytest.raises(HTTPException) as error:
        interactive_browser._deadline_ms(datetime.now(timezone.utc) - timedelta(seconds=1), 30_000)
    assert error.value.status_code == 408


def _page(url="https://example.com/", title="Example"):
    return {
        "url": url,
        "title": title,
        "text": "Public page evidence",
        "forms": [
            {"index": 0, "method": "get", "action": url, "fields": [{"name": "q", "type": "text", "required": False}]}
        ],
        "status_code": 200,
        "truncated": False,
    }


def test_work_session_navigation_and_ownership(client, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    _, headers = _auth(client)
    created = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"})
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["page"]["title"] == "Example"
    navigated = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={"action_type": "navigate", "url": "https://example.org/"},
    )
    assert navigated.status_code == 200, navigated.text
    assert navigated.json()["status"] == "completed"
    assert (
        client.get(f"/work/sessions/{session['id']}", headers=headers).json()["actions"][-1]["action_type"]
        == "navigate"
    )
    _, other = _auth(client)
    assert client.get(f"/work/sessions/{session['id']}", headers=other).status_code == 404
    assert client.delete(f"/work/sessions/{session['id']}", headers=other).status_code == 404
    assert client.delete(f"/work/sessions/{session['id']}", headers=headers).status_code == 204
    assert client.get(f"/work/sessions/{session['id']}", headers=headers).status_code == 404


def test_work_form_submission_requires_exact_approval(client, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    submitted = []

    def fake_submit(url, method, fields):
        submitted.append((url, method, fields))
        return type("Page", (), _page("https://example.com/results", "Results"))()

    monkeypatch.setattr(work_api, "submit", fake_submit)
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={
            "action_type": "submit_form",
            "url": "https://example.com/search",
            "method": "get",
            "fields": {"q": "falcon"},
        },
    )
    assert pending.status_code == 200, pending.text
    action = pending.json()
    assert action["status"] == "awaiting_approval"
    assert not submitted
    approved = client.post(f"/work/sessions/{session['id']}/actions/{action['id']}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert submitted == [("https://example.com/search", "get", {"q": "falcon"})]
    assert (
        client.post(f"/work/sessions/{session['id']}/actions/{action['id']}/approve", headers=headers).status_code
        == 409
    )


def test_work_rejects_credential_form_fields(client, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={
            "action_type": "submit_form",
            "url": "https://example.com/login",
            "method": "post",
            "fields": {"password": "not-stored"},
        },
    )
    assert pending.status_code == 422


def test_work_browser_blocks_private_network_and_embedded_credentials(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))],
    )
    with pytest.raises(HTTPException) as private_error:
        work_browser._safe_url("http://internal.example/")
    assert private_error.value.status_code == 422
    with pytest.raises(HTTPException) as credential_error:
        work_browser._safe_url("https://user:password@example.com/")
    assert credential_error.value.status_code == 422


def test_work_browser_rejects_sensitive_fields_before_persistence():
    with pytest.raises(HTTPException) as error:
        work_browser.validate_form_fields({"api_token": "must-not-be-stored"})
    assert error.value.status_code == 422


def test_interactive_browser_session_observes_and_approves_consequential_click(client, monkeypatch):
    calls = []

    def interactive(session, action_type, **kwargs):
        calls.append((action_type, kwargs))
        page = {
            "url": kwargs.get("url") or session.current_url,
            "title": "Interactive",
            "text": "Observed dynamic page",
            "accessibility": "- button \"Buy now\"",
            "elements": [{"ref": "e0", "tag": "button", "role": "button", "name": "Buy now", "type": "submit", "disabled": False, "visible": True}],
            "screenshot_available": True,
        }
        session.current_url = page["url"]
        session.title = page["title"]
        session.text_excerpt = page["text"]
        session.page_json = page
        session.screenshot_path = "mock.png"
        return page

    monkeypatch.setattr(work_api.interactive_browser, "execute", interactive)
    monkeypatch.setattr(
        work_api.interactive_browser, "describe_ref",
        lambda _session, _ref: {
            "ref": "e0", "tag": "button", "role": "button", "name": "Buy now", "type": "submit",
        },
    )
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Browser project"}).json()
    created = client.post("/work/sessions", headers=headers, json={
        "url": "https://example.com/", "project_id": project["id"], "runtime_mode": "interactive",
    })
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["runtime_mode"] == "interactive"
    assert session["page"]["elements"][0]["name"] == "Buy now"

    observed = client.post(
        f"/work/sessions/{session['id']}/actions", headers=headers,
        json={"action_type": "observe"},
    )
    assert observed.status_code == 200, observed.text
    pending = client.post(
        f"/work/sessions/{session['id']}/actions", headers=headers,
        json={"action_type": "click", "ref": "e0"},
    )
    assert pending.status_code == 200, pending.text
    action = pending.json()
    assert action["status"] == "awaiting_approval"
    assert action["payload"]["target_element"] == {
        "ref": "e0", "tag": "button", "role": "button", "name": "Buy now", "type": "submit",
    }
    assert [item[0] for item in calls] == ["navigate", "observe"]
    approved = client.post(
        f"/work/sessions/{session['id']}/actions/{action['id']}/approve", headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert [item[0] for item in calls] == ["navigate", "observe", "click"]
    assert calls[-1][1]["expected_target"] == action["payload"]["target_element"]

    another = client.post(
        f"/work/sessions/{session['id']}/actions", headers=headers,
        json={"action_type": "click", "ref": "e0"},
    ).json()
    _, outsider = _auth(client)
    assert client.post(
        f"/work/sessions/{session['id']}/actions/{another['id']}/reject", headers=outsider,
    ).status_code == 404
    rejected = client.post(
        f"/work/sessions/{session['id']}/actions/{another['id']}/reject", headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["completed_at"] is not None
    assert [item[0] for item in calls] == ["navigate", "observe", "click"]
    assert client.post(
        f"/work/sessions/{session['id']}/actions/{another['id']}/approve", headers=headers,
    ).status_code == 409
    assert client.post(
        f"/work/sessions/{session['id']}/actions/{another['id']}/reject", headers=headers,
    ).status_code == 409


def test_stale_inflight_browser_action_requires_review_after_restart(client, db_session, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(f"/work/sessions/{session['id']}/actions", headers=headers, json={
        "action_type": "submit_form", "url": "https://example.com/order", "method": "post",
        "fields": {"quantity": "1"},
    }).json()
    row = db_session.get(WorkAction, pending["id"])
    row.status = "running"
    row.started_at = datetime.now(timezone.utc) - timedelta(minutes=16)
    db_session.commit()
    detail = client.get(f"/work/sessions/{session['id']}", headers=headers)
    assert detail.status_code == 200
    reconciled = detail.json()["actions"][-1]
    assert reconciled["status"] == "outcome_unknown"
    assert reconciled["completed_at"] is not None
    with pytest.raises(HTTPException) as late_completion:
        work_api._settle_action(db_session, row, "completed", result={"remote": "late"})
    assert late_completion.value.status_code == 409
    assert client.get(f"/work/sessions/{session['id']}", headers=headers).json()["actions"][-1]["status"] == "outcome_unknown"
    assert client.post(f"/work/sessions/{session['id']}/actions/{pending['id']}/approve", headers=headers).status_code == 409
    assert client.post(f"/work/sessions/{session['id']}/actions/{pending['id']}/retry", headers=headers).status_code == 409


def test_interactive_upload_reads_only_project_owned_file_without_exposing_content(client, monkeypatch):
    calls = []

    def interactive(session, action_type, **kwargs):
        calls.append((action_type, kwargs))
        page = {
            "url": kwargs.get("url") or session.current_url, "title": "Upload", "text": "Ready",
            "accessibility": '- textbox "Upload"',
            "elements": [{
                "ref": "e0", "tag": "input", "role": "", "name": "Upload", "type": "file",
                "disabled": False, "visible": True,
            }], "screenshot_available": True,
        }
        session.current_url, session.title, session.text_excerpt = page["url"], page["title"], page["text"]
        session.page_json = page
        return page

    monkeypatch.setattr(work_api.interactive_browser, "execute", interactive)
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Upload project"}).json()
    from billing_support import grant_paid_code
    grant_paid_code(client, headers)
    proposal = client.post(f"/code/projects/{project['id']}/proposals", headers=headers, json={
        "title": "Add upload", "base_revision": 0,
        "changes": [{"operation": "create", "path": "docs/report.txt", "content": "private report body"}],
    }).json()
    accepted = client.post(
        f"/code/projects/{project['id']}/proposals/{proposal['id']}/accept", headers=headers,
        json={"expected_revision": 0},
    )
    assert accepted.status_code == 200, accepted.text
    session = client.post("/work/sessions", headers=headers, json={
        "url": "https://example.com/upload", "project_id": project["id"], "runtime_mode": "interactive",
    }).json()
    uploaded = client.post(f"/work/sessions/{session['id']}/actions", headers=headers, json={
        "action_type": "upload", "ref": "e0", "project_file": "docs/report.txt",
    })
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["status"] == "completed"
    assert uploaded.json()["payload"]["project_file"] == "docs/report.txt"
    assert "private report body" not in uploaded.text
    assert calls[-1][1]["upload_name"] == "report.txt"
    assert calls[-1][1]["upload_content"] == b"private report body"


def test_interactive_target_identity_rejects_changed_control():
    reviewed = {"ref": "e0", "tag": "button", "role": "button", "name": "Buy now", "type": "submit"}
    changed = {**reviewed, "name": "Delete account"}
    with pytest.raises(HTTPException) as error:
        work_api.interactive_browser._assert_expected_target(changed, reviewed)
    assert error.value.status_code == 409


def test_interactive_screenshot_is_bound_to_owned_session_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(interactive_browser, "SCREENSHOT_ROOT", tmp_path.resolve())
    session = SimpleNamespace(username="alice", id="session-a", screenshot_path=None)
    folder = interactive_browser._session_folder(session)
    folder.mkdir(parents=True)
    expected = folder / "latest.png"
    expected.write_bytes(b"png")
    session.screenshot_path = str(expected)
    assert interactive_browser.screenshot_file(session) == expected

    session.screenshot_path = str(tmp_path / "other.png")
    with pytest.raises(HTTPException) as error:
        interactive_browser.screenshot_file(session)
    assert error.value.status_code == 404

    session.screenshot_path = str(expected)
    interactive_browser.delete_session_data(session)
    assert not folder.exists()


def test_interactive_browser_encrypts_resumable_non_sensitive_field_state():
    session = SimpleNamespace(browser_state_encrypted=None)
    payload = {
        "storage_state": {"cookies": [{"name": "session", "value": "opaque"}], "origins": []},
        "field_state": [{
            "ref": "e1", "target": {"ref": "e1", "tag": "input", "role": "", "name": "Search", "type": "text"},
            "action": "type", "value": "Falcon query",
        }],
    }
    session.browser_state_encrypted = interactive_browser.encrypt_secret(__import__("json").dumps(payload))
    assert interactive_browser._state(session) == payload["storage_state"]
    assert interactive_browser._field_state(session) == payload["field_state"]
    assert "Falcon query" not in str(interactive_browser._state(session))


def test_failed_navigation_can_be_retried_as_a_new_durable_action(client, monkeypatch):
    failing = {"value": True}

    def fake_fetch(url):
        if url.endswith("/fails") and failing["value"]:
            raise HTTPException(502, "temporary provider failure")
        return type("Page", (), _page(url))()

    monkeypatch.setattr(work_api, "fetch", fake_fetch)
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    failed = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={"action_type": "navigate", "url": "https://example.com/fails"},
    )
    assert failed.status_code == 502
    detail = client.get(f"/work/sessions/{session['id']}", headers=headers).json()
    original = detail["actions"][-1]
    assert original["status"] == "failed"

    failing["value"] = False
    retried = client.post(f"/work/sessions/{session['id']}/actions/{original['id']}/retry", headers=headers)
    assert retried.status_code == 201, retried.text
    assert retried.json()["status"] == "completed"
    assert retried.json()["payload"]["retry_of"] == original["id"]
    assert (
        client.post(f"/work/sessions/{session['id']}/actions/{original['id']}/retry", headers=headers).status_code
        == 201
    )


def test_ambiguous_submission_requires_manual_review_and_cannot_retry(client, db_session, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    attempts = {"count": 0}

    def flaky_submit(url, method, fields):
        attempts["count"] += 1
        assert fields == {"q": "falcon"}
        raise HTTPException(502, "response lost after remote submission")

    monkeypatch.setattr(work_api, "submit", flaky_submit)
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={
            "action_type": "submit_form",
            "url": "https://example.com/search",
            "method": "get",
            "fields": {"q": "falcon"},
        },
    ).json()
    assert pending["payload"]["method"] == "get"
    assert pending["payload"]["fields"] == {"q": "falcon"}
    stored_payload = db_session.get(WorkAction, pending["id"]).payload_json
    assert "fields" not in stored_payload
    assert "falcon" not in str(stored_payload)
    assert stored_payload["fields_encrypted"] != pending["payload"]["fields"]["q"]
    assert (
        client.post(f"/work/sessions/{session['id']}/actions/{pending['id']}/approve", headers=headers).status_code
        == 502
    )
    detail = client.get(f"/work/sessions/{session['id']}", headers=headers).json()
    original = detail["actions"][-1]
    assert original["status"] == "outcome_unknown"
    assert "Verify the destination" in original["error"]
    assert original["completed_at"] is not None
    assert client.post(f"/work/sessions/{session['id']}/actions/{pending['id']}/retry", headers=headers).status_code == 409
    assert client.post(f"/work/sessions/{session['id']}/actions/{pending['id']}/approve", headers=headers).status_code == 409
    assert attempts["count"] == 1


def test_concurrent_approval_executes_external_submission_once(client, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    calls = []

    def slow_submit(url, method, fields):
        calls.append((url, method, fields))
        time.sleep(0.2)
        return type("Page", (), _page("https://example.com/results", "Results"))()

    monkeypatch.setattr(work_api, "submit", slow_submit)
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(
        f"/work/sessions/{session['id']}/actions",
        headers=headers,
        json={
            "action_type": "submit_form",
            "url": "https://example.com/search",
            "method": "get",
            "fields": {"q": "falcon"},
        },
    ).json()
    approval_url = f"/work/sessions/{session['id']}/actions/{pending['id']}/approve"
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.post, approval_url, headers=headers) for _ in range(2)]
        statuses = sorted(future.result().status_code for future in futures)
    assert statuses == [200, 409]
    assert len(calls) == 1


@pytest.mark.parametrize("interactive,legacy", [(False, False), (False, True), (True, True)])
def test_abandoned_navigation_recovers_without_overwriting_fresh_actions(client, db_session, monkeypatch, interactive, legacy):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    owner = db_session.get(WorkSession, session["id"])
    if interactive:
        owner.runtime_mode = "interactive"
    now = datetime.now(timezone.utc)
    stale = WorkAction(
        id="abandoned-navigation", session_id=owner.id, username=owner.username,
        action_type="navigate", status="running", target_url="https://example.org/",
        payload_json={}, created_at=now - timedelta(minutes=20),
        started_at=None if legacy else now - timedelta(minutes=16),
    )
    fresh = WorkAction(
        id="fresh-navigation", session_id=owner.id, username=owner.username,
        action_type="navigate", status="running", target_url="https://example.org/",
        payload_json={}, created_at=now - timedelta(minutes=20), started_at=now,
    )
    db_session.add_all([stale, fresh])
    db_session.commit()
    detail = client.get(f"/work/sessions/{owner.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    actions = {action["id"]: action for action in detail.json()["actions"]}
    assert actions[stale.id]["status"] == ("outcome_unknown" if interactive else "failed")
    assert actions[stale.id]["completed_at"]
    assert actions[fresh.id]["status"] == "running"
    with pytest.raises(HTTPException) as error:
        work_api._settle_action(db_session, stale, "completed", result={"late": True})
    assert error.value.status_code == 409
    retry = client.post(f"/work/sessions/{owner.id}/actions/{stale.id}/retry", headers=headers)
    assert retry.status_code == (409 if interactive else 201), retry.text
    if not interactive:
        assert retry.json()["status"] == "completed"
        assert retry.json()["started_at"] is not None


def test_unexpected_page_read_error_is_persisted_and_retryable(client, monkeypatch):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()

    def broken_fetch(url):
        raise RuntimeError("private transport information")

    monkeypatch.setattr(work_api, "fetch", broken_fetch)
    result = client.post(f"/work/sessions/{session['id']}/actions", headers=headers,
                         json={"action_type": "navigate", "url": "https://example.org/"})
    assert result.status_code == 502
    assert "private transport" not in result.text
    action = client.get(f"/work/sessions/{session['id']}", headers=headers).json()["actions"][-1]
    assert action["status"] == "failed"
    assert action["started_at"]
    assert action["completed_at"]
    retry = client.post(f"/work/sessions/{session['id']}/actions/{action['id']}/retry", headers=headers)
    assert retry.status_code == 502
    retried = client.get(f"/work/sessions/{session['id']}", headers=headers).json()["actions"][-1]
    assert retried["payload"]["retry_of"] == action["id"]
    assert retried["status"] == "failed"


def test_interactive_navigation_retry_preserves_browser_runtime(client, monkeypatch):
    calls = []
    failing = False

    def execute(session, action_type, **kwargs):
        calls.append((session.id, action_type, kwargs.get("url")))
        if failing:
            raise HTTPException(502, "Navigation failed")
        page = {"url": kwargs["url"], "title": "Dynamic page", "text": "Browser content", "elements": []}
        session.current_url = page["url"]
        session.page_json = page
        return page

    def forbidden_fetch(url):
        pytest.fail("Interactive retry must use the saved browser session")

    monkeypatch.setattr(work_api.interactive_browser, "execute", execute)
    monkeypatch.setattr(work_api, "fetch", forbidden_fetch)
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers,
                          json={"url": "https://example.com/", "runtime_mode": "interactive"}).json()
    failing = True
    result = client.post(f"/work/sessions/{session['id']}/actions", headers=headers,
                         json={"action_type": "navigate", "url": "https://example.org/"})
    assert result.status_code == 502
    action = client.get(f"/work/sessions/{session['id']}", headers=headers).json()["actions"][-1]
    assert action["status"] == "failed"
    failing = False
    retry = client.post(f"/work/sessions/{session['id']}/actions/{action['id']}/retry", headers=headers)
    assert retry.status_code == 201, retry.text
    assert retry.json()["result"]["title"] == "Dynamic page"
    assert retry.json()["status"] == "completed"
    assert calls[-1] == (session["id"], "navigate", "https://example.org/")
    restored = client.get(f"/work/sessions/{session['id']}", headers=headers).json()
    assert restored["page"]["url"] == "https://example.org/"


@pytest.mark.parametrize("broken_payload", [
    {"method": "post", "fields_encrypted": "unreadable-ciphertext-marker"},
    {"method": "post", "fields_encrypted": None},
    {"method": "post", "fields": ["invalid-legacy-value-marker"]},
])
def test_unreadable_form_stays_reviewable_and_rejectable_without_remote_attempt(
    client, db_session, monkeypatch, broken_payload,
):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    submitted = []
    monkeypatch.setattr(work_api, "submit", lambda *args: submitted.append(args))
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(f"/work/sessions/{session['id']}/actions", headers=headers,
                          json={"action_type": "submit_form", "method": "post", "fields": {"quantity": "2"}}).json()
    row = db_session.get(WorkAction, pending["id"])
    row.payload_json = broken_payload
    db_session.commit()
    detail = client.get(f"/work/sessions/{session['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    action = next(item for item in detail.json()["actions"] if item["id"] == row.id)
    assert action["status"] == "awaiting_approval"
    assert action["payload_error"]
    assert action["payload"] == {"method": "post"}
    assert "marker" not in detail.text
    approval = client.post(f"/work/sessions/{session['id']}/actions/{row.id}/approve", headers=headers)
    assert approval.status_code == 409, approval.text
    assert not submitted
    db_session.refresh(row)
    assert row.status == "awaiting_approval"
    assert row.started_at is None
    rejected = client.post(f"/work/sessions/{session['id']}/actions/{row.id}/reject", headers=headers)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["payload_error"]
    assert client.get(f"/work/sessions/{session['id']}", headers=headers).status_code == 200
    assert not submitted


@pytest.mark.parametrize("read_first", [False, True])
def test_expired_browser_approval_never_submits_and_requires_new_review(client, db_session, monkeypatch, read_first):
    monkeypatch.setattr(work_api, "fetch", lambda url: type("Page", (), _page(url))())
    calls = []
    monkeypatch.setattr(work_api, "submit", lambda *args: calls.append(args))
    _, headers = _auth(client)
    session = client.post("/work/sessions", headers=headers, json={"url": "https://example.com/"}).json()
    pending = client.post(f"/work/sessions/{session['id']}/actions", headers=headers,
                          json={"action_type": "submit_form", "method": "post", "fields": {"quantity": "2"}}).json()
    assert pending["approval_expires_at"]
    row = db_session.get(WorkAction, pending["id"])
    row.created_at = datetime.now(timezone.utc) - work_api.BROWSER_APPROVAL_WINDOW - timedelta(seconds=1)
    db_session.commit()
    if read_first:
        detail = client.get(f"/work/sessions/{session['id']}", headers=headers).json()
        assert next(action for action in detail["actions"] if action["id"] == row.id)["status"] == "expired"
    result = client.post(f"/work/sessions/{session['id']}/actions/{row.id}/approve", headers=headers)
    assert result.status_code == 409, result.text
    assert "expired" in result.text
    db_session.refresh(row)
    assert row.status == "expired"
    assert row.completed_at is not None
    assert row.started_at is None
    assert not calls
    assert client.post(f"/work/sessions/{session['id']}/actions/{row.id}/retry", headers=headers).status_code == 409

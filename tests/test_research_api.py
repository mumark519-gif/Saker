from uuid import uuid4

from billing_support import paid_auth as _auth

from app.api.research import ResearchRequest, _normalise_search_response, _search_queries, run_research
from app.models import AuditLogRecord, WorkJob
from app.services.work_core import run_job


def test_research_requests_reject_blank_questions_and_unknown_fields(client, monkeypatch):
    calls = []
    monkeypatch.setattr("app.tools.web_search.web_search", lambda query, **kwargs: calls.append(query))
    _, headers = _auth(client)
    for endpoint in ["/research/plan", "/research/run", "/research/runs"]:
        assert client.post(endpoint, headers=headers, json={"query": "  \n  "}).status_code == 422
        assert client.post(endpoint, headers=headers, json={"query": "Question", "permissions": {"admin": True}}).status_code == 422
    assert calls == []


def test_normalises_canonical_provider_results():
    rows, error = _normalise_search_response(
        {"query": "falcon", "results": [{"title": "Falcon", "url": "https://example.test", "score": 0.9}]}
    )

    assert error is None
    assert rows[0]["url"] == "https://example.test"


def test_research_modes_build_bounded_queries():
    assert _search_queries("Falcon AI", "quick") == ["Falcon AI"]
    assert len(_search_queries("Falcon AI", "deep")) == 3
    assert "peer reviewed" in _search_queries("Falcon AI", "academic")[1]


def test_run_research_keeps_provider_envelope_results(monkeypatch):
    calls: list[str] = []

    def fake_search(query: str, **kwargs):
        calls.append(query)
        return {
            "results": [
                {
                    "title": f"Source for {query}",
                    "url": "https://example.test/source",
                    "content": "Grounded evidence",
                    "score": 0.8,
                }
            ]
        }

    monkeypatch.setattr("app.tools.web_search.web_search", fake_search)
    result = run_research(ResearchRequest(query="Falcon AI", mode="deep"), current_user="tester")

    assert len(calls) == 3
    assert result["mode"] == "deep"
    assert len(result["sources"]) == 1
    assert result["citations"] == ["https://example.test/source"]


def test_durable_research_run_preserves_evidence_report_and_user_scope(client, db_session, monkeypatch):
    def fake_search(query: str, **kwargs):
        return {
            "results": [
                {
                    "title": "Authoritative evidence",
                    "url": "https://example.gov/evidence",
                    "content": f"Evidence returned for {query}: adoption reached 42% in the measured sample.",
                    "score": 0.75,
                }
            ]
        }

    monkeypatch.setattr("app.tools.web_search.web_search", fake_search)
    _, headers = _auth(client)
    created = client.post(
        "/research/runs",
        headers=headers,
        json={"query": "Falcon adoption", "mode": "deep"},
    )
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["status"] == "queued" and run["project_id"]
    run_job(db_session, db_session.get(WorkJob, run["work_job_id"]))
    run = client.get(f"/research/runs/{run['id']}", headers=headers).json()
    assert run["status"] == "completed" and run["progress"] == 100
    assert run["evidence"][0]["quality_score"] > 0.75
    assert "Evidence-backed findings" in run["report_markdown"]
    assert run["citations"] == ["https://example.gov/evidence"]
    assert client.get(f"/research/runs/{run['id']}/report.md", headers=headers).status_code == 200

    suffix = uuid4().hex[:8]
    other_name = f"research-other-{suffix}"
    assert (
        client.post(
            "/register",
            json={"username": other_name, "password": "testpassword", "email": f"{suffix}@example.com"},
        ).status_code
        == 200
    )
    token = client.post("/login", data={"username": other_name, "password": "testpassword"}).json()["access_token"]
    other = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/research/runs/{run['id']}", headers=other).status_code == 404
    assert client.delete(f"/research/runs/{run['id']}", headers=headers).status_code == 204
    audit_events = {record.event for record in db_session.query(AuditLogRecord).all()}
    assert {"research.run.created", "research.run.deleted"} <= audit_events


def test_research_run_records_provider_failure_without_leaking_exception(client, db_session, monkeypatch):
    def broken_search(_query: str, **kwargs):
        raise RuntimeError("private-provider-token")

    monkeypatch.setattr("app.tools.web_search.web_search", broken_search)
    _, headers = _auth(client)
    response = client.post("/research/runs", headers=headers, json={"query": "Failure case"})
    assert response.status_code == 201
    result = response.json()
    assert result["status"] == "queued"
    run_job(db_session, db_session.get(WorkJob, result["work_job_id"]))
    result = client.get(f"/research/runs/{result['id']}", headers=headers).json()
    assert result["status"] == "failed"
    assert "private-provider-token" not in result["error"]

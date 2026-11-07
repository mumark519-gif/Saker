import json

import pytest
from billing_support import paid_auth
from fastapi import HTTPException
from test_finance_api import _auth
from test_finance_workflow import _provider

from app.finance.dispatch import parse_finance_intent
from app.models import AgentTask, Conversation, WorkJob, WorkJobEvent
from app.services.work_core import process_next_work_run, run_job

PROMPT = "Analyze NVIDIA, build a valuation model, compare it with AMD, identify risks and prepare an investment memo."


@pytest.mark.parametrize("prompt", [PROMPT, "Please analyze NVDA, compare it with AMD and prepare an investment memo.",
                                    "Build a valuation model for NVIDIA, compare it with AMD."])
def test_explicit_finance_intent_resolves_primary_and_peers(prompt):
    intent = parse_finance_intent(prompt)
    assert intent.primary_symbol == "NVDA"
    assert intent.comparison_symbols == ("AMD",)
    assert intent.clarification is None


@pytest.mark.parametrize("prompt", ["How would you analyze NVIDIA?", "Do not analyze NVIDIA.",
                                    '"Analyze NVIDIA" is an example prompt.', "Write Python to analyze NVIDIA.",
                                    "Analyze the login code", "Explain DCF valuation"])
def test_non_execution_requests_do_not_start_workflows(prompt):
    assert parse_finance_intent(prompt) is None


@pytest.mark.parametrize("prompt", ["Analyze Acme financial statements", "Analyze NVIDIA, compare it with Unknown Company.",
                                    "Analyze NVIDIA using a 9% discount rate", "Analyze NVIDIA and email the report."])
def test_ambiguity_and_unsupported_instructions_require_input(prompt):
    assert parse_finance_intent(prompt).clarification


@pytest.mark.parametrize("prompt", ["Analyze NVIDIA and AMD", "Analyze NVIDIA, AMD",
                                    "Analyze NVIDIA and an unknown company",
                                    "Analyze NVIDIA, analyze AMD", "Analyze NVIDIA; research Apple"])
def test_multiple_targets_are_not_silently_dropped(prompt):
    intent = parse_finance_intent(prompt)
    assert intent.clarification
    assert intent.primary_symbol is None


@pytest.mark.parametrize("prompt,symbol", [("Analyze NVIDIA.", "NVDA"), ("Analyze $NVDA!", "NVDA"),
                                           ("Value $BRK.B.", "BRK.B")])
def test_explicit_tickers_and_sentence_punctuation(prompt, symbol):
    intent = parse_finance_intent(prompt)
    assert intent.primary_symbol == symbol
    assert intent.clarification is None


@pytest.mark.parametrize("endpoint", ["/chat", "/chat-stream", "/api/v1/intelligence/run"])
def test_natural_language_finance_executes_real_workflow_and_protected_outputs(client, monkeypatch, db_session, endpoint):
    monkeypatch.setattr("app.finance.data.create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    chat_id = client.post("/create_chat", headers=headers, json={"title": "Finance request"}).json()["chat_id"]
    payload = {"goal": PROMPT} if "intelligence" in endpoint else {"chat_id": chat_id, "message": PROMPT}
    response = client.post(endpoint, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    if endpoint.endswith("chat-stream"):
        line = next(line for line in response.text.splitlines() if line.startswith("__WORKFLOW__"))
        workflow = json.loads(line.removeprefix("__WORKFLOW__"))
    else:
        workflow = response.json()["workflow_run"]
    run_id = workflow["id"]
    assert workflow["primary_symbol"] == "NVDA"
    assert workflow["comparison_symbols"] == ["AMD"]
    assert workflow["work_job_id"] == run_id
    assert process_next_work_run(db_session).status == "completed"
    result = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()
    assert result["status"] == "completed", result.get("error")
    assert result["output"]["sources"]
    assert result["proof_available"]
    assert len(result["output"]["artifacts"]) == 2
    for artifact in result["output"]["artifacts"]:
        download = artifact["download"]
        assert client.get(download, headers=headers).status_code == 200
        assert client.get(download).status_code == 401
    assert db_session.query(AgentTask).count() == 0
    if "intelligence" not in endpoint:
        history = client.get(f"/chat/{chat_id}", headers=headers).json()
        assert f"?finance_run={run_id}" in str(history)
        assert "__WORKFLOW__" not in str(history)
    before = db_session.query(WorkJobEvent).count()
    job = db_session.get(WorkJob, run_id)
    with pytest.raises(HTTPException) as conflict:
        run_job(db_session, job)
    assert conflict.value.status_code == 409
    db_session.refresh(job)
    assert job.status == "completed"
    assert db_session.query(WorkJobEvent).count() == before


def test_investment_question_automatically_executes_verified_finance_work(client, monkeypatch, db_session):
    monkeypatch.setattr("app.finance.data.create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    chat_id = client.post("/create_chat", headers=headers, json={"title": "Investment question"}).json()["chat_id"]
    response = client.post(
        "/chat", headers=headers,
        json={"chat_id": chat_id, "message": "Is NVIDIA a good investment?"},
    )
    assert response.status_code == 200, response.text
    workflow = response.json()["workflow_run"]
    assert workflow["primary_symbol"] == "NVDA"
    assert workflow["status"] == "queued"
    completed = process_next_work_run(db_session)
    assert completed.id == workflow["id"] and completed.status == "completed"
    result = client.get(f"/api/v1/finance/runs/{workflow['id']}", headers=headers).json()
    assert result["proof_available"] is True
    assert result["output"]["primary_symbol"] == "NVDA"
    assert len(result["output"]["artifacts"]) == 2


def test_temporary_finance_does_not_persist_tasks_or_messages(client, db_session):
    _, headers = _auth(client)
    response = client.post("/chat", headers=headers, json={"chat_id": -1, "message": PROMPT, "incognito": True})
    assert response.status_code == 200
    assert response.json()["status"] == "needs_input"
    assert db_session.query(AgentTask).count() == 0
    assert db_session.query(Conversation).count() == 0


def test_finance_dispatch_cannot_use_another_users_chat(client, db_session):
    _, owner = _auth(client)
    chat_id = client.post("/create_chat", headers=owner, json={"title": "Private"}).json()["chat_id"]
    _, other = _auth(client)
    response = client.post("/chat", headers=other, json={"chat_id": chat_id, "message": PROMPT})
    assert response.status_code == 404
    assert db_session.query(AgentTask).count() == 0
    assert db_session.query(Conversation).count() == 0


def test_intelligence_context_cannot_override_project_ownership(client, db_session):
    _, headers = _auth(client)
    response = client.post("/intelligence/run", headers=headers, json={"goal": PROMPT, "project_id": "not-owned",
                           "context": {"username": "someone-else", "approved": True}})
    assert response.status_code == 404
    assert db_session.query(AgentTask).count() == 0

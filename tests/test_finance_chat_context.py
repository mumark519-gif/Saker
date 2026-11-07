import json

import pytest
from pydantic import ValidationError
from test_finance_api import _auth
from test_finance_workflow import _provider
from test_work_core import _project

from app.api.chat import ChatRequest
from app.finance.data import FinanceDataAuthenticationError
from app.finance.dispatch import parse_finance_intent
from app.models import Conversation
from app.services import chat_service, finance_context


def test_company_handoff_enters_shared_chat_context_with_citations(client, db_session, monkeypatch):
    username, headers = _auth(client)
    chat_id=client.post("/create_chat",headers=headers,json={"title":"Company analysis"}).json()["chat_id"]
    monkeypatch.setattr(finance_context,"create_finance_data_provider",_provider)
    monkeypatch.setattr(chat_service,"create_plan",lambda *_: {})
    monkeypatch.setattr(chat_service,"search_memories",lambda *_: [])
    monkeypatch.setattr(chat_service,"search_documents",lambda *_: [])
    request=ChatRequest(chat_id=chat_id,message="Is its revenue growing?",finance_symbol="NVDA")
    _,_,_,prompt,prepared=chat_service._prepare_chat_context(request,username,db_session)
    assert any(item.kind=="finance" for item in prepared.context.items)
    assert "NVDA" in prompt and "total_revenue" in prompt
    assert "income_statement" in prompt and "retrieved_at" in prompt
    assert "AI interpretation" in prompt
    assert db_session.query(Conversation).filter_by(chat_id=chat_id,role="user").count()==1


def test_company_context_fails_honestly_without_provider_secrets(db_session,monkeypatch):
    def unavailable():
        raise FinanceDataAuthenticationError("sensitive-provider-key")
    monkeypatch.setattr(finance_context,"create_finance_data_provider",unavailable)
    result=finance_context.resolve_company_context(db_session,"nvda")
    assert result["symbol"]=="NVDA" and result["status"]=="unavailable"
    assert "sensitive-provider-key" not in str(result)
    assert result["sources"]==[]


def test_chat_ownership_checked_before_context_fetch(client,monkeypatch):
    _,owner=_auth(client)
    _,outsider=_auth(client)
    chat_id=client.post("/create_chat",headers=owner,json={"title":"Private chat"}).json()["chat_id"]
    monkeypatch.setattr(finance_context,"create_finance_data_provider",lambda:pytest.fail("Unauthorized provider call"))
    for path in ("/chat","/chat-stream"):
        result=client.post(path,headers=outsider,json={"chat_id":chat_id,"message":"Revenue?","finance_symbol":"NVDA"})
        assert result.status_code==404,result.text
    with pytest.raises(ValidationError):
        ChatRequest(chat_id=chat_id,message="Revenue?",finance_symbol="NVDA; fetch secrets")


def test_incognito_finance_context_does_not_persist(db_session,monkeypatch):
    monkeypatch.setattr(finance_context,"create_finance_data_provider",_provider)
    monkeypatch.setattr(chat_service,"create_plan",lambda *_: {})
    request=ChatRequest(chat_id=-1,message="Is its revenue growing?",finance_symbol="NVDA",incognito=True)
    *_,prepared=chat_service._prepare_chat_context(request,"private-preview",db_session)
    assert any(item.kind=="finance" for item in prepared.context.items)
    assert db_session.query(Conversation).count()==0


def test_selected_company_resolves_explicit_report_request_without_bypassing_safety():
    assert parse_finance_intent("Build an investment memo",current_symbol="NVDA").primary_symbol=="NVDA"
    assert parse_finance_intent("Value it",current_symbol="NVDA") is None  # finance action must still be explicit
    assert parse_finance_intent("Build a DCF for this company",current_symbol="NVDA").primary_symbol=="NVDA"
    assert parse_finance_intent("Build an investment memo for UnknownCo",current_symbol="NVDA").clarification
    assert parse_finance_intent("Build an investment memo and send it",current_symbol="NVDA").clarification
    assert parse_finance_intent("Do not build an investment memo",current_symbol="NVDA") is None


def test_finance_intent_accepts_natural_investment_questions():
    assert parse_finance_intent("Is Apple a good investment?").primary_symbol == "AAPL"
    assert parse_finance_intent("Should I invest in $NVDA?").primary_symbol == "NVDA"
    assert parse_finance_intent("Tell me whether Microsoft is a sound investment").primary_symbol == "MSFT"


def test_finance_intent_keeps_ambiguous_or_transactional_requests_gated():
    assert parse_finance_intent("Is Acme a good investment?").clarification.startswith("Which company ticker")
    assert parse_finance_intent("Buy Apple stock") is None


@pytest.mark.parametrize("endpoint",["/chat","/chat-stream"])
def test_selected_company_generates_real_report_and_project_lineage(client,db_session,monkeypatch,endpoint):
    monkeypatch.setattr("app.finance.data.create_finance_data_provider",_provider)
    _,headers=_auth(client)
    project=_project(client,headers)
    chat_id=client.post("/create_chat",headers=headers,json={"title":"Company memo"}).json()["chat_id"]
    assert client.post(f"/chat/{chat_id}/project/{project['id']}",headers=headers).status_code==200
    response=client.post(endpoint,headers=headers,json={"chat_id":chat_id,"message":"Build an investment memo", "finance_symbol":"NVDA"})
    assert response.status_code==200,response.text
    if endpoint.endswith("stream"):
        workflow=json.loads(next(line.removeprefix("__WORKFLOW__") for line in response.text.splitlines() if line.startswith("__WORKFLOW__")))
    else:
        workflow=response.json()["workflow_run"]
    # Chat admits durable work; the independent worker, not this request,
    # must produce the report and its persisted verification evidence.
    from app.services import work_core
    pending=client.get(f"/finance/runs/{workflow['id']}",headers=headers).json()
    assert pending["status"]=="queued"
    assert not pending.get("proof_available") and pending.get("output") is None
    executed=work_core.process_next_work_run(db_session)
    assert executed is not None and executed.id==workflow["id"]
    assert executed.status=="completed" and executed.proof_json, executed.error
    result=client.get(f"/finance/runs/{workflow['id']}",headers=headers).json()
    assert result["status"]=="completed",result.get("error")
    assert workflow["project_id"]==project["id"]
    assert result["output"]["primary_symbol"]=="NVDA"
    assert len(result["output"]["artifacts"])==2
    for artifact in result["output"]["artifacts"]:
        assert client.get(artifact["download"],headers=headers).status_code==200

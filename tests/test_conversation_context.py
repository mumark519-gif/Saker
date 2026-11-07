from test_finance_api import _auth

from app.api import chat as chat_api
from app.models import AuditLogRecord, Chat


def test_conversation_context_persists_restores_clears_and_is_audited(client,db_session,monkeypatch):
    username,headers=_auth(client)
    chat_id=client.post("/create_chat",headers=headers,json={"title":"Company context"}).json()["chat_id"]
    monkeypatch.setattr(chat_api.chat_service,"chat",lambda request,*args,**kwargs:{"company":request.finance_symbol})
    first=client.post("/chat",headers=headers,json={"chat_id":chat_id,"message":"Revenue?","finance_symbol":"nvda"})
    assert first.status_code==200 and first.json()["company"]=="NVDA"
    db_session.expire_all()
    assert db_session.get(Chat,chat_id).context_json=={"finance_symbol":"NVDA"}
    assert client.get(f"/chat/{chat_id}/context",headers=headers).json()=={"finance_symbol":"NVDA", "news_story_id":None}
    restored=client.post("/chat",headers=headers,json={"chat_id":chat_id,"message":"And its margins?"})
    assert restored.json()["company"]=="NVDA"
    assert db_session.query(AuditLogRecord).filter_by(username=username,event="chat.context_updated").count()==1
    assert client.put(f"/chat/{chat_id}/context",headers=headers,json={"finance_symbol":None}).status_code==200
    assert client.post("/chat",headers=headers,json={"chat_id":chat_id,"message":"Hello"}).json()["company"] is None
    assert db_session.query(AuditLogRecord).filter_by(username=username,event="chat.context_updated").count()==2


def test_context_references_do_not_grant_permissions_and_are_owner_scoped(client):
    _,owner=_auth(client)
    _,outsider=_auth(client)
    chat_id=client.post("/create_chat",headers=owner,json={"title":"Private"}).json()["chat_id"]
    for path in (f"/chat/{chat_id}/context",f"/v1/chat/{chat_id}/context"):
        assert client.get(path,headers=outsider).status_code==404
        assert client.put(path,headers=outsider,json={"finance_symbol":"NVDA"}).status_code==404
    assert client.put(f"/chat/{chat_id}/context",headers=owner,json={"finance_symbol":"NVDA","approved":True}).status_code==422
    assert client.put(f"/chat/{chat_id}/context",headers=owner,json={"finance_symbol":"NVDA; secrets"}).status_code==422
    assert client.put(f"/chat/{chat_id}/context",headers=owner,json={}).status_code==422


def test_temporary_requests_neither_read_nor_write_saved_context(client,db_session,monkeypatch):
    _,headers=_auth(client)
    chat_id=client.post("/create_chat",headers=headers,json={"title":"Private toggle"}).json()["chat_id"]
    client.put(f"/chat/{chat_id}/context",headers=headers,json={"finance_symbol":"NVDA"})
    monkeypatch.setattr(chat_api.chat_service,"chat",lambda request,*args,**kwargs:{"company":request.finance_symbol})
    temporary=client.post("/chat",headers=headers,json={"chat_id":chat_id,"message":"Hi","incognito":True})
    assert temporary.json()["company"] is None
    selected=client.post("/chat",headers=headers,json={"chat_id":chat_id,"message":"Hi","incognito":True,"finance_symbol":"AMD"})
    assert selected.json()["company"]=="AMD"
    db_session.expire_all()
    assert db_session.get(Chat,chat_id).context_json["finance_symbol"]=="NVDA"

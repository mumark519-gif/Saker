from datetime import datetime, timezone
from uuid import uuid4

from test_finance_api import _auth

from app.models import Chat, EditableArtifact, FinanceCompanyEntity


def test_platform_search_is_grouped_bounded_and_owner_scoped(client, db_session):
    username, owner = _auth(client)
    other, outsider = _auth(client)
    for name in ("Alpha one", "Alpha two", "Alpha three"):
        db_session.add(Chat(username=username, title=name))
    db_session.add(Chat(username=other, title="Alpha secret"))
    db_session.add(EditableArtifact(id=uuid4().hex, username=username, title="Alpha memo", content="private", kind="report"))
    db_session.add(FinanceCompanyEntity(symbol="ALPHA", name="Alpha Company", provider="boundary-test",
                                      updated_at=datetime.now(timezone.utc)))
    db_session.commit()
    response=client.get("/v1/search", headers=owner, params={"q":"Alpha", "limit":2})
    assert response.status_code==200, response.text
    groups={group["type"]:group for group in response.json()["groups"]}
    assert groups["chats"]["has_more"] is True
    assert len(groups["chats"]["items"])==2
    assert groups["artifacts"]["items"][0]["title"]=="Alpha memo"
    assert "content" not in groups["artifacts"]["items"][0]
    assert groups["finance"]["items"][0]["id"]=="ALPHA"
    second=client.get("/search", headers=owner, params={"q":"Alpha","limit":2,"offset":2}).json()
    assert next(group for group in second["groups"] if group["type"]=="chats")["items"][0]["title"]=="Alpha two"
    filtered=client.get("/search",headers=owner,params={"q":"Alpha","group":"chats","limit":2,"offset":2}).json()
    assert len(filtered["groups"])==1
    assert filtered["groups"][0]["type"]=="chats"
    assert filtered["groups"][0]["has_more"] is False
    assert client.get("/search",headers=owner,params={"q":"Alpha","group":"credentials"}).status_code==422
    others=client.get("/search",headers=outsider,params={"q":"Alpha"}).json()
    assert next(group for group in others["groups"] if group["type"]=="artifacts")["items"]==[]
    assert [item["title"] for group in others["groups"] if group["type"]=="chats" for item in group["items"]]==["Alpha secret"]


def test_platform_search_requires_auth_and_treats_wildcards_literally(client, db_session):
    username, headers=_auth(client)
    db_session.add(Chat(username=username,title="Ordinary title"))
    db_session.commit()
    assert client.get("/search",params={"q":"title"}).status_code==401
    result=client.get("/search",headers=headers,params={"q":"%%"}).json()
    assert all(not group["items"] for group in result["groups"])
    assert client.get("/search",headers=headers,params={"q":"a"}).status_code==422
    assert client.get("/search",headers=headers,params={"q":"title","limit":100}).status_code==422
    catalogs=client.get("/search",headers=headers,params={"q":"GitHub"}).json()
    github=next(group for group in catalogs["groups"] if group["type"]=="connectors")["items"][0]
    assert github["status"]=="live_pat"

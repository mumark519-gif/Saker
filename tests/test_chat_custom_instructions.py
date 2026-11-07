from __future__ import annotations


def test_prepare_chat_includes_custom_instructions(client, db_session, monkeypatch):
    from app.api.chat import ChatRequest
    from app.services import chat_service, preference_service

    username = "prefs_chat_user"
    password = "testpassword"
    assert client.post("/register", json={"username": username, "password": password}).status_code == 200
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    chat_id = client.post("/create_chat", headers=headers, json={"title": "Prefs"}).json()["chat_id"]

    preference_service.set_custom_instructions(
        db_session,
        username,
        "Always answer in bullet points and cite assumptions.",
    )
    monkeypatch.setattr(chat_service, "create_plan", lambda *_: {})
    monkeypatch.setattr(chat_service, "search_documents", lambda *_: [])
    monkeypatch.setattr(chat_service, "search_memories", lambda *_: [])

    request = ChatRequest(chat_id=chat_id, message="Summarize Falcon briefly.")
    *_, prepared = chat_service._prepare_chat_context(request, username, db_session)

    system_items = [item for item in prepared.context.items if item.kind == "system"]
    assert system_items
    assert "Always answer in bullet points and cite assumptions." in system_items[0].content


def test_incognito_prepare_skips_custom_instructions(client, db_session, monkeypatch):
    from app.api.chat import ChatRequest
    from app.services import chat_service, preference_service

    username = "prefs_incognito_user"
    password = "testpassword"
    assert client.post("/register", json={"username": username, "password": password}).status_code == 200
    preference_service.set_custom_instructions(db_session, username, "Secret account style.")
    monkeypatch.setattr(chat_service, "create_plan", lambda *_: {})
    monkeypatch.setattr(chat_service, "search_documents", lambda *_: [])
    monkeypatch.setattr(chat_service, "search_memories", lambda *_: [])

    request = ChatRequest(chat_id=1, message="Hello", incognito=True)
    *_, prepared = chat_service._prepare_chat_context(request, username, db_session)
    assert not any(item.kind == "system" for item in prepared.context.items)
    assert "Secret account style." not in prepared.prompt

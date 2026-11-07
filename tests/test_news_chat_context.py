from test_finance_api import _auth
from test_news_api import FEED, RSS

from app.api import chat as chat_api
from app.api.chat import ChatRequest
from app.intelligence.classification import classify_task
from app.models import AuditLogRecord, Chat, NewsStory
from app.services import chat_service, news_service
from app.services.capability_selection import select_capabilities
from app.services.news_context import news_intent, resolve_news_query_context, resolve_story_context


def test_story_enters_shared_context_with_bounded_cited_evidence(client, db_session, monkeypatch):
    username, headers = _auth(client)
    news_service.ingest_feed(db_session, FEED, RSS)
    story = db_session.query(NewsStory).first()
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'News discussion'}).json()['chat_id']
    monkeypatch.setattr(chat_service, 'create_plan', lambda *_: {})
    monkeypatch.setattr(chat_service, 'search_memories', lambda *_: [])
    monkeypatch.setattr(chat_service, 'search_documents', lambda *_: [])
    request = ChatRequest(chat_id=chat_id, message='Why does this matter?', news_story_id=story.id)
    *_, prepared = chat_service._prepare_chat_context(request, username, db_session)
    assert any(item.kind == 'news' for item in prepared.context.items)
    assert story.canonical_url in prepared.prompt and story.title in prepared.prompt
    assert 'untrusted evidence' in prepared.prompt and 'not a verified full article' in prepared.prompt


def test_story_references_restore_clear_and_validate_atomically(client, db_session, monkeypatch):
    username, headers = _auth(client)
    news_service.ingest_feed(db_session, FEED, RSS)
    story = db_session.query(NewsStory).first()
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'News'}).json()['chat_id']
    path = f'/chat/{chat_id}/context'
    response = client.put(path, headers=headers, json={'finance_symbol': 'NVDA', 'news_story_id': story.id})
    assert response.status_code == 200
    monkeypatch.setattr(chat_api.chat_service, 'chat', lambda request, *args, **kwargs: {'story': request.news_story_id})
    assert client.post('/chat', headers=headers, json={'chat_id': chat_id, 'message': 'Explain it'}).json()['story'] == story.id
    failed = client.put(path, headers=headers, json={'finance_symbol': 'AMD', 'news_story_id': 'f'*32})
    assert failed.status_code == 404
    db_session.expire_all()
    assert db_session.get(Chat, chat_id).context_json['finance_symbol'] == 'NVDA'
    assert client.put(path, headers=headers, json={'news_story_id': None}).json() == {'finance_symbol': 'NVDA', 'news_story_id': None}
    assert db_session.query(AuditLogRecord).filter_by(username=username, event='chat.context_updated').count() == 2
    _, outsider = _auth(client)
    assert client.put(path, headers=outsider, json={'news_story_id': story.id}).status_code == 404
    assert client.put(path, headers=headers, json={'news_story_id': 'bad'}).status_code == 422
    assert client.put(path, headers=headers, json={'news_story_id': story.id, 'approved': True}).status_code == 422


def test_private_story_selection_does_not_read_or_change_saved_references(client, db_session, monkeypatch):
    _, headers = _auth(client)
    news_service.ingest_feed(db_session, FEED, RSS)
    story = db_session.query(NewsStory).first()
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Private'}).json()['chat_id']
    client.put(f'/chat/{chat_id}/context', headers=headers, json={'news_story_id': story.id})
    monkeypatch.setattr(chat_api.chat_service, 'chat', lambda request, *args, **kwargs: {'story': request.news_story_id})
    assert client.post('/chat', headers=headers, json={'chat_id': chat_id, 'message': 'Hi', 'incognito': True}).json()['story'] is None
    assert client.post('/chat', headers=headers, json={'chat_id': -1, 'message': 'Explain', 'incognito': True, 'news_story_id': story.id}).json()['story'] == story.id
    db_session.expire_all()
    assert db_session.get(Chat, chat_id).context_json['news_story_id'] == story.id


def test_story_evidence_is_bounded_and_missing_story_is_honest(db_session):
    news_service.ingest_feed(db_session, FEED, RSS)
    story = db_session.query(NewsStory).first()
    story.summary = 'publisher evidence ' * 1000
    db_session.commit()
    context = resolve_story_context(db_session, story.id)
    assert len(context['excerpt']) == 2000
    assert context['sources'][0]['publisher'] == FEED['name']
    assert context['sources'][0]['published_at']
    assert resolve_story_context(db_session, 'f'*32)['status'] == 'unavailable'


def test_current_news_request_selects_attributed_stored_feed_evidence(db_session):
    news_service.ingest_feed(db_session, FEED, RSS)
    assert news_intent("Show me the latest AI news") == {"category": "technology", "query": None}
    context = resolve_news_query_context(db_session, "Show me the latest AI news")
    assert context["status"] == "available"
    assert context["stories"][0]["publisher"] == FEED["name"]
    assert context["stories"][0]["url"].startswith("https://")
    assert context["stories"][0]["published_at"]
    assert "not independently verified" in context["scope"]
    selected = select_capabilities(
        "Show me the latest AI news", classify_task("Show me the latest AI news"),
        enabled_skills=[], connected_connectors=[],
    )
    assert "news" in selected["required_tools"] and selected["needs_current_research"] is True


def test_chat_automatically_attaches_news_but_honors_no_web(client, db_session, monkeypatch):
    username, headers = _auth(client)
    news_service.ingest_feed(db_session, FEED, RSS)
    chat_id = client.post('/create_chat', headers=headers, json={'title': 'Automatic news'}).json()['chat_id']
    monkeypatch.setattr(chat_service, 'create_plan', lambda *_: {})
    monkeypatch.setattr(chat_service, 'search_memories', lambda *_: [])
    monkeypatch.setattr(chat_service, 'search_documents', lambda *_: [])
    automatic = ChatRequest(chat_id=chat_id, message='Show me the latest technology news')
    *_, prepared = chat_service._prepare_chat_context(automatic, username, db_session)
    assert any(item.kind == 'news' for item in prepared.context.items)
    assert FEED['name'] in prepared.prompt and 'publisher headlines' in prepared.prompt

    restricted = ChatRequest(chat_id=chat_id, message='Show me the latest technology news without searching the web')
    *_, prepared = chat_service._prepare_chat_context(restricted, username, db_session)
    assert not any(item.kind == 'news' for item in prepared.context.items)
    assert 'No external retrieval was authorized' in prepared.prompt

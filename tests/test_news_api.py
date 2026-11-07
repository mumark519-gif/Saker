from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from test_finance_api import _auth
from test_work_core import _project

from app.api import news as news_api
from app.models import AuditLogRecord, EditableArtifact, NewsStory, NewsStoryRevision, UsageRecord
from app.services import news_service
from app.services.ai.providers import ProviderError

FEED = {"name": "Example publisher", "url": "https://news.example.com/rss.xml", "category": "technology"}
RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Example</title>
<item><title>Chip maker reports results</title><link>https://news.example.com/chips</link>
<description>Reported revenue rose.</description><pubDate>Mon, 28 Sep 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_news_ingestion_deduplicates_and_preserves_source_timestamp(client, db_session):
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    assert news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed) == 1
    assert news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed) == 1
    _, headers = _auth(client)
    result = client.get("/news/stories", headers=headers, params={"category": "technology"})
    assert result.status_code == 200, result.text
    stories = result.json()["stories"]
    assert len(stories) == 1
    assert stories[0]["source"] == "Example publisher"
    assert stories[0]["published_at"].startswith("2026-09-28T10:00:00")
    assert stories[0]["url"] == "https://news.example.com/chips"
    assert isinstance(stories[0]["stale"], bool)
    row = db_session.get(NewsStory, stories[0]["id"])
    assert news_service.serialize_story(row, observed_at=observed)["stale"] is False
    assert news_service.serialize_story(row, observed_at=observed + timedelta(days=2))["stale"] is True


def test_news_feed_pages_are_bounded_and_reachable(client, db_session):
    rss = b"""<rss><channel>
    <item><title>First report</title><link>https://news.example.com/first</link></item>
    <item><title>Second report</title><link>https://news.example.com/second</link></item>
    <item><title>Third report</title><link>https://news.example.com/third</link></item>
    </channel></rss>"""
    news_service.ingest_feed(db_session, FEED, rss)
    _, headers = _auth(client)
    first = client.get("/news/stories", headers=headers, params={"limit": 2}).json()
    assert len(first["stories"]) == 2
    assert first["has_more"] is True and first["next_offset"] == 2
    second = client.get("/news/stories", headers=headers,
                        params={"limit": 2, "offset": first["next_offset"]}).json()
    assert len(second["stories"]) == 1
    assert second["has_more"] is False and second["next_offset"] is None
    assert len({story["id"] for story in first["stories"] + second["stories"]}) == 3
    assert client.get("/news/stories", headers=headers, params={"offset": -1}).status_code == 422


def test_news_excerpt_brief_is_attributed_metered_and_fails_honestly(client, db_session, monkeypatch):
    news_service.ingest_feed(db_session, FEED, RSS)
    _, headers = _auth(client)
    story = client.get("/news/stories", headers=headers).json()["stories"][0]
    monkeypatch.setattr(news_api.model_router, "generate_with_meta", lambda task, prompt, **kwargs: (
        "The publisher reports that revenue rose.", SimpleNamespace(provider="test-model", model="test-v1")))
    response = client.post(f"/news/stories/{story['id']}/brief", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["scope"] == "publisher_headline_and_excerpt"
    assert data["citation"]["url"] == story["url"]
    assert "has not verified the full article" in data["limitation"]
    assert db_session.query(UsageRecord).filter_by(kind="news_brief").count() == 1
    assert db_session.query(AuditLogRecord).filter_by(event="news.story.brief_generated").count() == 1
    artifact = client.get(f"/artifacts/editable/{data['artifact_id']}", headers=headers)
    assert artifact.status_code == 200, artifact.text
    assert story["url"] in artifact.json()["content"]
    assert data["limitation"] in artifact.json()["content"]
    assert "test-v1" in artifact.json()["content"]
    assert artifact.json()["current_version"] == 1
    _, outsider = _auth(client)
    assert client.get(f"/artifacts/editable/{data['artifact_id']}", headers=outsider).status_code == 404
    project = _project(client, headers)
    moved = client.put(f"/artifacts/editable/{data['artifact_id']}", headers=headers, json={
        "title": artifact.json()["title"], "content": artifact.json()["content"],
        "project_id": project["id"], "expected_version": 1,
    })
    assert moved.status_code == 200, moved.text
    assert moved.json()["project_id"] == project["id"]
    assert moved.json()["current_version"] == 2

    def unavailable(*_args, **_kwargs):
        raise ProviderError("credential secret", retryable=False)
    monkeypatch.setattr(news_api.model_router, "generate_with_meta", unavailable)
    failed = client.post(f"/news/stories/{story['id']}/brief", headers=headers)
    assert failed.status_code == 503
    assert "credential secret" not in failed.text
    assert db_session.query(UsageRecord).filter_by(kind="news_brief").count() == 1
    assert db_session.query(EditableArtifact).count() == 1


def test_news_saved_stories_are_owner_scoped_and_work_handoff_is_pending(client, db_session):
    news_service.ingest_feed(db_session, FEED, RSS)
    _, owner = _auth(client)
    project = _project(client, owner)
    story = client.get("/news/stories", headers=owner).json()["stories"][0]
    saved = client.post(f"/news/stories/{story['id']}/save", headers=owner)
    assert saved.status_code == 200 and saved.json()["saved"] is True
    assert len(client.get("/news/stories", headers=owner, params={"saved_only": True}).json()["stories"]) == 1
    _, outsider = _auth(client)
    assert client.get("/news/stories", headers=outsider, params={"saved_only": True}).json()["stories"] == []
    denied = client.post(f"/news/stories/{story['id']}/investigate", headers=outsider,
                         json={"project_id": project["id"]})
    assert denied.status_code == 404
    handoff = client.post(f"/news/stories/{story['id']}/investigate", headers=owner,
                          json={"project_id": project["id"]})
    assert handoff.status_code == 201, handoff.text
    assert handoff.json()["status"] == "pending"
    context_step = next(step for step in handoff.json()["steps"] if step["kind"] == "context")
    assert context_step["input"]["source_context"]["news"]["sources"][0]["url"] == story["url"]
    assert handoff.json()["proof_available"] is False
    assert client.delete(f"/news/stories/{story['id']}/save", headers=owner).status_code == 204
    assert client.get("/news/stories", headers=owner, params={"saved_only": True}).json()["stories"] == []


def test_news_feed_parser_rejects_entities_and_untrusted_links():
    with pytest.raises(ValueError, match="declarations"):
        news_service.parse_feed(b'<!DOCTYPE x [<!ENTITY bad "x">]><rss/>', FEED["url"])
    content = b"<rss><channel><item><title>Bad URL</title><link>javascript:alert(1)</link></item></channel></rss>"
    assert news_service.parse_feed(content, FEED["url"]) == []
    assert news_service.parse_feed(b"<rss><channel><item><title>No link</title></item></channel></rss>", FEED["url"]) == []


def test_news_scheduler_refreshes_due_feed_without_refetching_each_cycle(db_session, monkeypatch):
    monkeypatch.setattr(news_service, "configured_feeds", lambda: [FEED])
    calls = []
    monkeypatch.setattr(news_service, "_fetch_feed", lambda _url: calls.append(_url) or RSS)
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    assert news_service.refresh_due_feeds(db_session, observed_at=observed)[0]["status"] == "ok"
    assert news_service.refresh_due_feeds(db_session, observed_at=observed + timedelta(minutes=5)) == []
    assert news_service.refresh_due_feeds(db_session, observed_at=observed + timedelta(minutes=16))[0]["status"] == "ok"
    assert calls == [FEED["url"], FEED["url"]]


def test_news_alerts_match_fresh_new_stories_once_and_remain_owner_scoped(client, db_session):
    _, owner = _auth(client)
    created = client.post("/news/alerts", headers=owner, json={"keyword": "chip maker"})
    assert created.status_code == 201, created.text
    alert_id = created.json()["id"]
    assert client.post("/news/alerts", headers=owner, json={"keyword": "CHIP MAKER"}).status_code == 409
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed)
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed + timedelta(minutes=20))
    events = client.get("/news/alert-events", headers=owner)
    assert events.status_code == 200, events.text
    assert len(events.json()["events"]) == 1
    assert events.json()["events"][0]["keyword"] == "chip maker"
    _, outsider = _auth(client)
    assert client.get("/news/alert-events", headers=outsider).json()["events"] == []
    assert client.patch(f"/news/alerts/{alert_id}", headers=outsider, json={"enabled": False}).status_code == 404
    paused = client.patch(f"/news/alerts/{alert_id}", headers=owner, json={"enabled": False})
    assert paused.status_code == 200 and paused.json()["enabled"] is False


def test_news_alerts_ignore_stale_or_undated_items(client, db_session):
    _, headers = _auth(client)
    assert client.post("/news/alerts", headers=headers, json={"keyword": "chip maker"}).status_code == 201
    news_service.ingest_feed(db_session, FEED, RSS,
                             observed_at=datetime(2026, 10, 1, 11, tzinfo=timezone.utc))
    assert client.get("/news/alert-events", headers=headers).json()["events"] == []


def test_news_cluster_exposes_source_timeline_without_claiming_verification(client, db_session):
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    second_feed = {"name": "Second publisher", "url": "https://other.example.com/rss.xml", "category": "technology"}
    second_rss = RSS.replace(b"https://news.example.com/chips", b"https://other.example.com/chips")
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed)
    news_service.ingest_feed(db_session, second_feed, second_rss, observed_at=observed)
    _, headers = _auth(client)
    stories = client.get("/news/stories", headers=headers).json()["stories"]
    assert len(stories) == 2
    result = client.get(f"/news/clusters/{stories[0]['id']}", headers=headers)
    assert result.status_code == 200, result.text
    cluster = result.json()
    assert cluster["sources"] == ["Example publisher", "Second publisher"]
    assert len(cluster["timeline"]) == 2
    assert all(item["url"].startswith("https://") for item in cluster["timeline"])
    assert "not independent fact verification" in cluster["note"]
    assert client.get("/news/clusters/not-a-story-id", headers=headers).status_code == 404


def test_news_cluster_groups_related_wording_but_excludes_unrelated_headlines(client, db_session):
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed)
    second_feed = {"name": "Second publisher", "url": "https://other.example.com/rss.xml", "category": "technology"}
    related = RSS.replace(b"Chip maker reports results", b"Chip maker reports quarterly results").replace(
        b"https://news.example.com/chips", b"https://other.example.com/chips")
    news_service.ingest_feed(db_session, second_feed, related, observed_at=observed)
    unrelated = RSS.replace(b"Chip maker reports results", b"Software vendor launches cloud product").replace(
        b"https://news.example.com/chips", b"https://other.example.com/software")
    news_service.ingest_feed(db_session, second_feed, unrelated, observed_at=observed)
    _, headers = _auth(client)
    stories = client.get("/news/stories", headers=headers).json()["stories"]
    anchor = next(story for story in stories if story["title"] == "Chip maker reports results")
    cluster = client.get(f"/news/clusters/{anchor['id']}", headers=headers).json()
    assert {story["title"] for story in cluster["stories"]} == {
        "Chip maker reports results", "Chip maker reports quarterly results",
    }
    assert len(cluster["timeline"]) == 2


def test_news_timeline_records_actual_publisher_updates_only(client, db_session):
    observed = datetime(2026, 9, 28, 11, tzinfo=timezone.utc)
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed)
    news_service.ingest_feed(db_session, FEED, RSS, observed_at=observed + timedelta(minutes=15))
    revised = RSS.replace(b"Reported revenue rose.", b"Publisher revised reported revenue.")
    news_service.ingest_feed(db_session, FEED, revised, observed_at=observed + timedelta(minutes=30))
    _, headers = _auth(client)
    story = client.get("/news/stories", headers=headers).json()["stories"][0]
    timeline = client.get(f"/news/clusters/{story['id']}", headers=headers).json()["timeline"]
    assert len(timeline) == 2
    assert timeline[0]["summary"] == "Reported revenue rose."
    assert timeline[1]["summary"] == "Publisher revised reported revenue."
    assert timeline[0]["observed_at"] != timeline[1]["observed_at"]
    assert db_session.query(NewsStoryRevision).count() == 2

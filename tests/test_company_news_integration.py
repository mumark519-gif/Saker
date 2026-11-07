from types import SimpleNamespace

from test_finance_api import _auth
from test_work_core import _project

from app.api import finance as finance_api
from app.models import FinanceCompanyEntity, NewsStoryCompanyMention
from app.services import news_service

FEED = {"name": "Example publisher", "url": "https://news.example.com/rss.xml", "category": "business"}
RSS = b"""<rss><channel>
<item><title>Apple reports revenue growth</title><link>https://news.example.com/apple</link>
<description>Apple shares were discussed in the report.</description></item>
<item><title>Pineapple harvest rises</title><link>https://news.example.com/fruit</link>
<description>Fruit supply increased.</description></item>
</channel></rss>"""


def test_provider_company_identity_links_sourced_news_in_both_products(client, db_session, monkeypatch):
    news_service.ingest_feed(db_session, FEED, RSS)
    _, headers = _auth(client)
    before = client.get("/news/stories", headers=headers).json()["stories"]
    assert all(story["linked_companies"] == [] for story in before)

    def get_overview(symbol):
        assert symbol == "AAPL"
        return SimpleNamespace(to_dict=lambda: {"symbol": "AAPL", "name": "Apple Inc.",
            "citations": [{"provider": "provider-test", "dataset": "OVERVIEW"}]})

    monkeypatch.setattr(finance_api, "create_finance_data_provider",
                        lambda: SimpleNamespace(get_company_overview=get_overview))
    overview = client.get("/finance/companies/AAPL", headers=headers)
    assert overview.status_code == 200, overview.text
    assert db_session.get(FinanceCompanyEntity, "AAPL").provider == "provider-test"

    stories = client.get("/news/stories", headers=headers).json()["stories"]
    apple = next(story for story in stories if "Apple reports" in story["title"])
    fruit = next(story for story in stories if "Pineapple" in story["title"])
    assert apple["linked_companies"] == [{"symbol": "AAPL", "name": "Apple Inc.",
        "match_reason": "name", "identity_provider": "provider-test"}]
    assert fruit["linked_companies"] == []

    related = client.get("/finance/companies/AAPL/news-stories", headers=headers)
    assert related.status_code == 200, related.text
    assert [story["id"] for story in related.json()["stories"]] == [apple["id"]]
    assert related.json()["stories"][0]["url"] == apple["url"]
    assert db_session.query(NewsStoryCompanyMention).filter_by(symbol="AAPL").count() == 1

    project = _project(client, headers)
    handoff = client.post(f"/news/stories/{apple['id']}/investigate", headers=headers,
                          json={"project_id": project["id"]})
    assert handoff.status_code == 201, handoff.text
    context_step = next(step for step in handoff.json()["steps"] if step["kind"] == "context")
    assert context_step["input"]["source_context"]["news"]["linked_companies"][0]["symbol"] == "AAPL"
    assert "not evidence of price impact or causation" in handoff.json()["goal"]


def test_new_feed_revision_recomputes_company_mentions(client, db_session, monkeypatch):
    _, headers = _auth(client)
    monkeypatch.setattr(finance_api, "create_finance_data_provider", lambda:
                        SimpleNamespace(get_company_overview=lambda symbol: SimpleNamespace(to_dict=lambda:
                            {"symbol": symbol, "name": "Apple Inc.", "citations": [{"provider": "provider-test"}]})))
    assert client.get("/finance/companies/AAPL", headers=headers).status_code == 200
    news_service.ingest_feed(db_session, FEED, RSS)
    assert db_session.query(NewsStoryCompanyMention).filter_by(symbol="AAPL").count() == 1
    revised = RSS.replace(b"Apple reports revenue growth", b"Revenue growth reported")
    revised = revised.replace(b"Apple shares were discussed in the report.", b"No company is named.")
    news_service.ingest_feed(db_session, FEED, revised)
    assert db_session.query(NewsStoryCompanyMention).filter_by(symbol="AAPL").count() == 0


def test_company_backfill_accepts_punctuated_name_and_cashtag(client, db_session, monkeypatch):
    rss = b"""<rss><channel>
    <item><title>Bank-of-America expands payments</title><link>https://news.example.com/bank</link></item>
    <item><title>$BAC moves after earnings</title><link>https://news.example.com/cashtag</link></item>
    <item><title>American banks rise</title><link>https://news.example.com/other</link></item>
    </channel></rss>"""
    news_service.ingest_feed(db_session, FEED, rss)
    _, headers = _auth(client)
    monkeypatch.setattr(finance_api, "create_finance_data_provider", lambda:
                        SimpleNamespace(get_company_overview=lambda symbol: SimpleNamespace(to_dict=lambda:
                            {"symbol": symbol, "name": "Bank of America Corp.",
                             "citations": [{"provider": "provider-test"}]})))
    assert client.get("/finance/companies/BAC", headers=headers).status_code == 200
    related = client.get("/finance/companies/BAC/news-stories", headers=headers)
    assert related.status_code == 200
    assert {story["title"] for story in related.json()["stories"]} == {
        "Bank-of-America expands payments", "$BAC moves after earnings"}

"""Operator-configured, bounded RSS/Atom ingestion with source provenance."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
from uuid import uuid4
from xml.etree import ElementTree as ET

import requests
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.models import FinanceCompanyEntity, NewsAlert, NewsAlertEvent, NewsFeedState, NewsStory, NewsStoryRevision
from app.services.company_entities import refresh_story_mentions
from app.services.work_browser import _safe_url

MAX_FEEDS = 12
MAX_FEED_BYTES = 2_000_000
MAX_ITEMS_PER_FEED = 50
REFRESH_INTERVAL = timedelta(minutes=15)
_SPACE = re.compile(r"\s+")
_HEADLINE_STOPWORDS = {"about", "after", "amid", "from", "into", "over", "that", "their", "this", "with"}


def related_headline(left: str, right: str) -> bool:
    """Conservative lexical grouping; never evidence that the underlying claim is true."""
    def terms(value: str) -> set[str]:
        return {term for term in re.findall(r"[a-z0-9]{4,}", value.casefold())
                if term not in _HEADLINE_STOPWORDS}

    first, second = terms(left), terms(right)
    common = first & second
    return len(common) >= 3 and len(common) / len(first | second) >= 0.6


def utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _clean_text(value: str | None, limit: int) -> str:
    plain = BeautifulSoup(html.unescape(value or ""), "html.parser").get_text(" ", strip=True)
    return _SPACE.sub(" ", plain).strip()[:limit]


def _public_link(value: str, base: str) -> str | None:
    link = urljoin(base, str(value or "").strip())
    parsed = urlparse(link)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port not in {None, 80, 443} or len(link) > 2048:
        return None
    if parsed.hostname.lower() == "localhost" or parsed.hostname.lower().endswith(".localhost"):
        return None
    try:
        if not ipaddress.ip_address(parsed.hostname).is_global:
            return None
    except ValueError:
        pass
    return link


def _published(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return utc(parsed)


def _child_text(element: ET.Element, names: set[str]) -> str | None:
    for child in element:
        if child.tag.rsplit("}", 1)[-1].lower() in names and child.text:
            return child.text.strip()
    return None


def parse_feed(content: bytes, base_url: str) -> list[dict]:
    if len(content) > MAX_FEED_BYTES:
        raise ValueError("News feed exceeded the 2 MB limit")
    upper = content.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError("News feed XML declarations are not supported")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError("News feed is invalid XML") from exc
    kind = root.tag.rsplit("}", 1)[-1].lower()
    if kind not in {"rss", "feed", "rdf"}:
        raise ValueError("News source must provide RSS or Atom")
    items = [item for item in root.iter() if item.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}]
    parsed: list[dict] = []
    for item in items[:MAX_ITEMS_PER_FEED]:
        title = _clean_text(_child_text(item, {"title"}), 500)
        summary = _clean_text(_child_text(item, {"description", "summary", "content"}), 3000)
        raw_link = _child_text(item, {"link"})
        if not raw_link:
            raw_link = next((str(child.attrib.get("href") or "") for child in item
                             if child.tag.rsplit("}", 1)[-1].lower() == "link"
                             and child.attrib.get("rel", "alternate") == "alternate"), "")
        if not raw_link or not raw_link.strip():
            continue
        link = _public_link(raw_link, base_url)
        if not title or not link:
            continue
        date = _published(_child_text(item, {"pubdate", "published", "updated", "date"}))
        words = sorted(set(re.findall(r"[a-z0-9]{4,}", title.casefold())))[:12]
        cluster_key = hashlib.sha256(" ".join(words).encode()).hexdigest()[:24]
        parsed.append({"title": title, "summary": summary, "url": link,
                       "published_at": date, "cluster_key": cluster_key})
    return parsed


def configured_feeds() -> list[dict]:
    raw = os.getenv("FALCON_NEWS_RSS_FEEDS_JSON", "[]")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("FALCON_NEWS_RSS_FEEDS_JSON must be valid JSON") from exc
    if not isinstance(value, list) or len(value) > MAX_FEEDS:
        raise ValueError("News feed configuration must be a list of at most 12 licensed feeds")
    result = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("Each news feed needs a name and public URL")
        name = str(item.get("name") or "").strip()[:160]
        url = str(item.get("url") or "").strip()
        category = str(item.get("category") or "top").strip().lower()
        if not name or not _public_link(url, url) or category not in {
            "top", "business", "markets", "technology", "science", "world",
        }:
            raise ValueError("News feed configuration has an invalid name, URL, or category")
        result.append({"name": name, "url": url, "category": category})
    return result


def ingest_feed(db: Session, feed: dict, content: bytes, *, observed_at: datetime | None = None) -> int:
    observed = utc(observed_at) or datetime.now(timezone.utc)
    items = parse_feed(content, feed["url"])
    alerts = db.query(NewsAlert).filter(
        NewsAlert.enabled == 1,
        (NewsAlert.category == feed["category"]) | NewsAlert.category.is_(None),
    ).all()
    companies = db.query(FinanceCompanyEntity).all()
    for item in items:
        identifier = hashlib.sha256(item["url"].encode()).hexdigest()[:32]
        row = db.get(NewsStory, identifier)
        is_new = row is None
        prior = None if row is None else (
            row.title, row.summary, row.source_name, row.feed_url, utc(row.published_at)
        )
        if row is None:
            row = NewsStory(id=identifier, canonical_url=item["url"], first_seen_at=observed)
            db.add(row)
        row.title = item["title"]
        row.summary = item["summary"]
        row.source_name = feed["name"]
        row.feed_url = feed["url"]
        row.category = feed["category"]
        row.cluster_key = item["cluster_key"]
        row.published_at = item["published_at"] or row.published_at
        row.last_seen_at = observed
        refresh_story_mentions(db, row, companies, observed)
        current = (row.title, row.summary, row.source_name, row.feed_url, utc(row.published_at))
        if prior != current:
            db.add(NewsStoryRevision(
                id=uuid4().hex, story_id=row.id, title=row.title, summary=row.summary,
                source_name=row.source_name, feed_url=row.feed_url,
                published_at=row.published_at, observed_at=observed,
            ))
        published = utc(row.published_at)
        if is_new and published is not None and observed - timedelta(hours=24) <= published <= observed + timedelta(minutes=5):
            haystack = " " + _SPACE.sub(" ", re.sub(r"[^\w]+", " ", f"{row.title} {row.summary}".casefold())).strip() + " "
            for alert in alerts:
                needle = _SPACE.sub(" ", re.sub(r"[^\w]+", " ", alert.keyword.casefold())).strip()
                if needle and f" {needle} " in haystack:
                    db.add(NewsAlertEvent(
                        id=uuid4().hex, alert_id=alert.id, story_id=row.id,
                        username=alert.username, created_at=observed,
                    ))
                    alert.last_triggered_at = observed
    state_id = hashlib.sha256(feed["url"].encode()).hexdigest()[:32]
    state = db.get(NewsFeedState, state_id)
    if state is None:
        state = NewsFeedState(id=state_id, feed_url=feed["url"])
        db.add(state)
    state.source_name = feed["name"]
    state.category = feed["category"]
    state.last_checked_at = observed
    state.last_success_at = observed
    state.last_error_type = None
    state.story_count = len(items)
    db.commit()
    return len(items)


def _fetch_feed(url: str) -> bytes:
    current = _safe_url(url)
    for _ in range(4):
        response = requests.get(current, timeout=15, allow_redirects=False, stream=True,
                                headers={"User-Agent": "FalconNews/1.0"})
        try:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise ValueError("News feed redirect had no destination")
                current = _safe_url(urljoin(current, location))
                continue
            response.raise_for_status()
            pieces = []
            total = 0
            for piece in response.iter_content(65_536):
                total += len(piece)
                if total > MAX_FEED_BYTES:
                    raise ValueError("News feed exceeded the 2 MB limit")
                pieces.append(piece)
            return b"".join(pieces)
        finally:
            response.close()
    raise ValueError("News feed redirected too many times")


def refresh_due_feeds(db: Session, *, observed_at: datetime | None = None) -> list[dict]:
    observed = utc(observed_at) or datetime.now(timezone.utc)
    outcomes = []
    for feed in configured_feeds():
        state_id = hashlib.sha256(feed["url"].encode()).hexdigest()[:32]
        state = db.get(NewsFeedState, state_id)
        if state and utc(state.last_checked_at) and utc(state.last_checked_at) > observed - REFRESH_INTERVAL:
            continue
        try:
            count = ingest_feed(db, feed, _fetch_feed(feed["url"]), observed_at=observed)
            outcomes.append({"source": feed["name"], "status": "ok", "stories": count})
        except Exception as exc:
            db.rollback()
            state = db.get(NewsFeedState, state_id)
            if state is None:
                state = NewsFeedState(id=state_id, feed_url=feed["url"])
                db.add(state)
            state.source_name = feed["name"]
            state.category = feed["category"]
            state.last_checked_at = observed
            state.last_error_type = type(exc).__name__
            state.story_count = state.story_count or 0
            db.commit()
            outcomes.append({"source": feed["name"], "status": "error", "error_type": type(exc).__name__})
    return outcomes


def serialize_story(row: NewsStory, *, saved: bool = False, observed_at: datetime | None = None,
                    linked_companies: list[dict] | None = None) -> dict:
    observed = utc(observed_at) or datetime.now(timezone.utc)
    published = utc(row.published_at)
    return {
        "id": row.id, "title": row.title, "summary": row.summary,
        "url": row.canonical_url, "source": row.source_name, "feed_url": row.feed_url,
        "category": row.category, "cluster_key": row.cluster_key,
        "published_at": published, "first_seen_at": utc(row.first_seen_at),
        "last_seen_at": utc(row.last_seen_at), "saved": saved,
        "linked_companies": linked_companies or [],
        "stale": published is None or published < observed - timedelta(hours=24),
    }

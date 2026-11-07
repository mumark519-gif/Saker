"""Shared, provider-verified company identities and conservative News mentions."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import or_

from app.models import FinanceCompanyEntity, NewsStory, NewsStoryCompanyMention

_WORD = re.compile(r"[^\w]+", re.UNICODE)
_SUFFIX = re.compile(r"\b(?:incorporated|inc|corporation|corp|limited|ltd|plc|co)\.?$", re.IGNORECASE)


def _name_key(name: str) -> str:
    compact = " ".join(_WORD.sub(" ", name.casefold()).split())
    return " ".join(_SUFFIX.sub("", compact).split())


def mention_reason(story: NewsStory, entity: FinanceCompanyEntity) -> str | None:
    """Return only explicit publisher-text matches; never infer market causation."""
    title = story.title or ""
    summary = story.summary or ""
    text = f"{title} {summary}"
    if re.search(rf"(?<!\w)\${re.escape(entity.symbol)}(?!\w)", text, re.IGNORECASE):
        return "cashtag"
    name = _name_key(entity.name)
    if len(name) < 4:
        return None
    haystack = " " + " ".join(_WORD.sub(" ", text.casefold()).split()) + " "
    if f" {name} " in haystack:
        return "name"
    return None


def refresh_story_mentions(db, story: NewsStory, entities: list[FinanceCompanyEntity], observed_at: datetime) -> None:
    db.query(NewsStoryCompanyMention).filter_by(story_id=story.id).delete(synchronize_session=False)
    for entity in entities:
        reason = mention_reason(story, entity)
        if reason:
            db.add(NewsStoryCompanyMention(story_id=story.id, symbol=entity.symbol,
                                           match_reason=reason, observed_at=observed_at))


def register_company(db, overview: dict) -> FinanceCompanyEntity:
    symbol = str(overview.get("symbol") or "").strip().upper()
    name = str(overview.get("name") or "").strip()
    if not symbol or not name or len(symbol) > 32 or len(name) > 300:
        raise ValueError("Finance provider returned incomplete company identity")
    citations = overview.get("citations") or []
    provider = str(citations[0].get("provider") or "unknown")[:120] if citations else "unknown"
    entity = db.get(FinanceCompanyEntity, symbol)
    if entity is None:
        entity = FinanceCompanyEntity(symbol=symbol)
        db.add(entity)
    entity.name = name
    entity.provider = provider
    entity.updated_at = datetime.now(timezone.utc)
    db.flush()

    # Backfill prior stories when a company is first verified or renamed.
    # Candidate search must not require the raw provider name: publisher text
    # may punctuate a multiword name differently or mention only a cashtag.
    first_word = _name_key(name).split(" ")[0]
    needles = [f"${symbol}"]
    if len(first_word) >= 4:
        needles.append(first_word)
    clauses = []
    for needle in needles:
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses.extend((NewsStory.title.ilike(f"%{escaped}%", escape="\\"),
                        NewsStory.summary.ilike(f"%{escaped}%", escape="\\")))
    candidates = db.query(NewsStory).filter(or_(*clauses)).all()
    prior = db.query(NewsStory).join(NewsStoryCompanyMention).filter(
        NewsStoryCompanyMention.symbol == symbol).all()
    stories = {row.id: row for row in [*candidates, *prior]}
    for story in stories.values():
        reason = mention_reason(story, entity)
        db.query(NewsStoryCompanyMention).filter_by(story_id=story.id, symbol=symbol).delete(synchronize_session=False)
        if reason:
            db.add(NewsStoryCompanyMention(story_id=story.id, symbol=symbol,
                                           match_reason=reason, observed_at=entity.updated_at))
    db.commit()
    return entity


def mentions_for_stories(db, story_ids: list[str]) -> dict[str, list[dict]]:
    if not story_ids:
        return {}
    rows = db.query(NewsStoryCompanyMention, FinanceCompanyEntity).join(
        FinanceCompanyEntity, FinanceCompanyEntity.symbol == NewsStoryCompanyMention.symbol,
    ).filter(NewsStoryCompanyMention.story_id.in_(story_ids)).all()
    result: dict[str, list[dict]] = {}
    for mention, company in rows:
        result.setdefault(mention.story_id, []).append({
            "symbol": company.symbol, "name": company.name,
            "match_reason": mention.match_reason, "identity_provider": company.provider,
        })
    return result

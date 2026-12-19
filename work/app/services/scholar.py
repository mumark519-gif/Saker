"""Academic search, like Perplexity's Academic focus: papers from OpenAlex (250M+ works, free, no key).

Each result has the title, year, authors, journal or venue, how often it's cited, an open-access link when there is
one, and the abstract, so Saker can cite real papers instead of blog posts about them.
"""
from __future__ import annotations

import re
from typing import Any

import requests

ENDPOINT = "https://api.openalex.org/works"
CONTACT = "support@saker.llc"  # OpenAlex's "polite pool": faster, more reliable answers

SPEC = {
    "name": "search_papers",
    "description": (
        "Search scholarly papers (journals, conferences, preprints) for evidence: medicine, science, economics, "
        "education, engineering and more. Returns title, year, authors, venue, citation count, a link (open access "
        "when there is one) and the abstract. Use it in research when claims should rest on studies, not news. "
        "sort: relevance (default), citations (most cited first) or newest. from_year limits to recent work."),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "from_year": {"type": "integer"},
            "sort": {"type": "string", "enum": ["relevance", "citations", "newest"]},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}


class ScholarError(RuntimeError):
    """Safe to show and to give the model."""


def _abstract(inverted: dict[str, list[int]] | None, limit: int = 1200) -> str:
    """OpenAlex keeps abstracts as word → positions; put the words back in order."""
    if not inverted:
        return ""
    words: list[tuple[int, str]] = [(pos, word) for word, places in inverted.items() for pos in places]
    text = " ".join(word for _, word in sorted(words))
    return (text[:limit] + "…") if len(text) > limit else text


def search(query: str, *, from_year: int | None = None, sort: str = "relevance", limit: int = 8,
           get: Any = None) -> list[dict[str, Any]]:
    query = re.sub(r"\s+", " ", str(query or "")).strip()[:300]
    if not query:
        raise ScholarError("Search for something specific.")
    params: dict[str, Any] = {"search": query, "per-page": max(1, min(limit, 15)), "mailto": CONTACT}
    filters = ["is_retracted:false"]
    if from_year:
        filters.append(f"from_publication_date:{int(from_year)}-01-01")
    params["filter"] = ",".join(filters)
    if sort == "citations":
        params["sort"] = "cited_by_count:desc"
    elif sort == "newest":
        params["sort"] = "publication_date:desc"
    try:
        response = (get or requests.get)(ENDPOINT, params=params, timeout=20)
        response.raise_for_status()
        works = response.json().get("results") or []
    except Exception as exc:  # noqa: BLE001
        raise ScholarError("Paper search isn't answering right now. Use web_search instead.") from exc
    out = []
    for w in works:
        authors = [str(((a or {}).get("author") or {}).get("display_name") or "") for a in w.get("authorships") or []]
        authors = [a for a in authors if a]
        venue = (((w.get("primary_location") or {}).get("source") or {}).get("display_name")) or ""
        open_link = ((w.get("open_access") or {}).get("oa_url")) or ""
        doi = str(w.get("doi") or "")
        url = open_link or doi or str(w.get("id") or "")
        out.append({
            "title": str(w.get("display_name") or w.get("title") or "")[:300],
            "year": w.get("publication_year"),
            "authors": ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else ""),
            "venue": str(venue)[:160],
            "cited_by": int(w.get("cited_by_count") or 0),
            "url": url,
            "doi": doi,
            "open_access": bool(open_link),
            "type": w.get("type") or "",
            "abstract": _abstract(w.get("abstract_inverted_index")),
        })
    return out

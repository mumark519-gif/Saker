"""Only real sources: a cited link must be a page Saker actually got during the task.

Models sometimes write a citation to a page they never saw (a plausible-looking URL from memory). A person who clicks
it finds a missing page or one that doesn't say what the answer claims, and stops trusting every other citation. Saker
keeps a citation only when its link came back from a tool in this conversation (search results, a page it read, the
browser, a helper's findings) or the person gave it; any other numbered citation is taken out of the answer, and
Saker Care ideas only carry sources Saker opened.
"""
from __future__ import annotations

import re
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit

_URL = re.compile(r"https?://[^\s\"'<>()\[\]{}\\]+", re.IGNORECASE)
# A numbered citation right after a claim: "grew 12% [1](https://…)". Its leading space goes with it.
_CITATION = re.compile(r"[ \t]?\[(\d{1,3})\]\((https?://[^)\s]+)\)")
_TRACKING = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref_src")
OPENING_TOOLS = {"web_fetch", "browser", "my_chrome"}


def normalize(url: str) -> str:
    """One spelling per page: no scheme, no www., no fragment, no tracking parameters, no trailing slash."""
    try:
        parts = urlsplit(str(url).strip().rstrip(".,;:"))
    except ValueError:
        return ""
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    host = host[4:] if host.startswith("www.") else host
    path = re.sub(r"/{2,}", "/", parts.path or "").rstrip("/")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                             if not k.lower().startswith(_TRACKING)))
    return f"{host}{path}" + (f"?{query}" if query else "")


def _page(key: str) -> str:
    """The page without its query: a citation that adds or drops a query on a page Saker got still counts."""
    return key.split("?", 1)[0]


def urls_in(value: Any) -> set[str]:
    """Every link in a piece of text or a tool result (strings, lists and dicts, however nested)."""
    found: set[str] = set()
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            found.update(m.group(0) for m in _URL.finditer(item))
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return found


class Known:
    """The pages Saker got in a conversation, matched by normalize()."""

    def __init__(self, urls: Iterable[str] = ()):
        self.keys: set[str] = set()
        self.pages: set[str] = set()
        self.add(urls)

    def add(self, urls: Iterable[str]) -> None:
        for url in urls:
            if key := normalize(url):
                self.keys.add(key)
                self.pages.add(_page(key))

    def __contains__(self, url: object) -> bool:
        key = normalize(str(url))
        return bool(key) and (key in self.keys or _page(key) in self.pages)


def known_in_conversation(agent: dict, goal: str = "") -> Known:
    """Links that came back from a tool in this conversation, or that the person wrote themselves."""
    known = Known(urls_in(goal))
    for message in agent.get("messages") or []:
        content = message.get("content")
        if message.get("role") == "user":  # the person's words and every tool result Saker received
            known.add(urls_in(content))
    for entry in agent.get("transcript") or []:
        if entry.get("type") == "user":
            known.add(urls_in(entry.get("text")))
        elif entry.get("type") == "tool":
            known.add(urls_in([entry.get("sources"), entry.get("url"), entry.get("helpers")]))
        elif entry.get("type") in {"artifact", "file"}:
            known.add(urls_in(entry.get("url")))
    return known


def opened_in_conversation(agent: dict) -> Known:
    """Pages Saker actually opened and read (not just saw in search results): web_fetch, its browser, their Chrome,
    and pages its helpers cite from their own reading."""
    known = Known()
    for entry in agent.get("transcript") or []:
        if entry.get("type") != "tool" or entry.get("status") == "error":
            continue
        if entry.get("tool") in OPENING_TOOLS:
            known.add(urls_in([entry.get("sources"), entry.get("url")]))
        elif entry.get("tool") == "run_helpers":
            known.add(urls_in([h.get("answer") for h in entry.get("helpers") or [] if isinstance(h, dict)]))
    return known


def drop_unknown(text: str, known: Known) -> tuple[str, list[str]]:
    """Take out numbered citations whose link Saker never got. Returns the cleaned text and the links taken out."""
    removed: list[str] = []

    def keep_or_drop(match: re.Match[str]) -> str:
        if match.group(2) in known:
            return match.group(0)
        removed.append(match.group(2))
        return ""

    cleaned = _CITATION.sub(keep_or_drop, text)
    return cleaned, removed


def clean_answer(agent: dict, goal: str = "") -> int:
    """Clean the text Saker wrote since the person last wrote. Returns how many citations were taken out."""
    texts = []
    for entry in agent.get("transcript") or []:
        if entry.get("type") == "user":
            texts = []
        elif entry.get("type") == "text":
            texts.append(entry)
    if not any(_CITATION.search(entry.get("text") or "") for entry in texts):
        return 0
    known = known_in_conversation(agent, goal)
    removed = 0
    for entry in texts:
        cleaned, dropped = drop_unknown(entry.get("text") or "", known)
        if dropped:
            entry["text"] = cleaned
            removed += len(dropped)
    return removed

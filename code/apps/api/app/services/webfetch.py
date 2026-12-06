"""Let agents read public web pages: docs, error messages, release notes, API references.

Only public http(s) addresses are allowed. Private, loopback and link-local addresses are refused,
including after redirects, so an agent can't be used to reach Saker's own network.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

MAX_BYTES = 1_500_000
MAX_CHARS = 30_000


class FetchError(Exception):
    pass


def _check_public(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise FetchError("Only http and https web addresses can be opened.")
    host = parsed.hostname
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise FetchError(f"Couldn't find {host}.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise FetchError("That address isn't on the public internet.")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "article", "header", "footer", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag == "li":
            self.out.append("- ")

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):  # noqa: ANN001
        if self._in_title:
            self.title += data
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    p = _Text()
    p.feed(html)
    text = "".join(p.out)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return p.title.strip(), text.strip()


def fetch(url: str, *, timeout: float = 20) -> dict:
    url = url.strip()
    current = url
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": "SakerAgent/1.0 (+https://saker.llc)"}) as client:
        for _ in range(4):
            _check_public(current)
            resp = client.get(current)
            if resp.is_redirect and resp.headers.get("location"):
                current = urljoin(current, resp.headers["location"])
                continue
            break
        else:
            raise FetchError("Too many redirects.")
    body = resp.content[:MAX_BYTES]
    ctype = resp.headers.get("content-type", "")
    raw = body.decode(resp.encoding or "utf-8", errors="replace")
    if "html" in ctype:
        title, text = html_to_text(raw)
    else:
        title, text = "", raw
    truncated = len(text) > MAX_CHARS
    return {"url": str(resp.url), "status": resp.status_code, "title": title[:200], "content": text[:MAX_CHARS], "truncated": truncated}


def search(query: str, *, max_results: int = 6) -> dict:
    """Search the web (Tavily). Returns titles, links and short extracts the agent can follow up with fetch_url."""
    from app.config import get_settings

    key = get_settings().tavily_api_key
    if not key:
        raise FetchError("Web search isn't set up on this server.")
    query = (query or "").strip()
    if not query:
        raise FetchError("Say what to search for.")
    resp = httpx.post(
        "https://api.tavily.com/search",
        json={"api_key": key, "query": query[:400], "search_depth": "basic", "max_results": max(1, min(max_results, 10)),
              "include_answer": True},
        timeout=25,
    )
    if resp.status_code == 429:
        raise FetchError("Web search is busy. Try again in a moment.")
    if resp.status_code >= 400:
        raise FetchError("Web search didn't work this time.")
    data = resp.json()
    return {
        "query": query,
        "answer": (data.get("answer") or "")[:1500],
        "results": [
            {"title": str(r.get("title") or "")[:200], "url": r.get("url"), "snippet": str(r.get("content") or "")[:600]}
            for r in (data.get("results") or [])[:10]
        ],
    }

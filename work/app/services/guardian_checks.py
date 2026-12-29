"""Real checks of what a Guardian looks after: no AI, no cost, run every day.

For each site or page: is it up, how fast it answers, HTTPS, the basics search engines and people see first
(title, description, one main heading), images without a description, and broken links (a sample of the links on
the page). Every address, including redirects and the links checked, goes through the same public-address check
as Saker's web reader, so a Guardian can never be pointed at internal servers.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from fastapi import HTTPException

from app.services.work_browser import USER_AGENT, _safe_url

SECURITY_HEADERS = {"strict-transport-security": "HSTS", "content-security-policy": "Content-Security-Policy",
                    "x-content-type-options": "X-Content-Type-Options", "x-frame-options": "X-Frame-Options",
                    "referrer-policy": "Referrer-Policy"}
LIGHTHOUSE = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
LIGHTHOUSE_EVERY_DAYS = 7
MAX_BYTES = 3_000_000
LINKS_TO_CHECK = 15
SLOW_MS = 3000


def _get(url: str, *, method: str = "GET", timeout: float = 15) -> tuple[requests.Response, str, float]:
    """Follow up to 5 redirects, checking every hop. Returns (response, final url, milliseconds)."""
    current = _safe_url(url)
    started = time.monotonic()
    for _ in range(6):
        response = requests.request(method, current, headers={"User-Agent": USER_AGENT}, timeout=timeout,
                                    allow_redirects=False, stream=True)
        if response.is_redirect and response.headers.get("location"):
            response.close()
            current = _safe_url(urljoin(current, response.headers["location"]))
            continue
        return response, current, (time.monotonic() - started) * 1000
    raise HTTPException(502, "It redirects too many times.")


def _read(response: requests.Response) -> bytes:
    body = bytearray()
    for chunk in response.iter_content(64 * 1024):
        body.extend(chunk)
        if len(body) >= MAX_BYTES:
            break
    response.close()
    return bytes(body)


def _link_ok(url: str) -> bool | None:
    """True/False for a link, None when it can't be checked (not a public web address)."""
    try:
        response, _, _ = _get(url, method="HEAD", timeout=10)
        status = response.status_code
        response.close()
        if status in {405, 403, 501}:  # some sites refuse HEAD: ask properly
            response, _, _ = _get(url, timeout=10)
            status = response.status_code
            response.close()
        return status < 400
    except HTTPException:
        return None
    except requests.RequestException:
        return False


def check_site(url: str) -> dict[str, Any]:
    """Measure one site or page. Never raises: problems are part of the result."""
    at = datetime.now(timezone.utc).isoformat()
    try:
        response, final, ms = _get(url)
    except HTTPException as exc:
        return {"url": url, "at": at, "up": False, "issues": [str(exc.detail)]}
    except requests.RequestException:
        return {"url": url, "at": at, "up": False, "issues": ["It didn't answer: the site may be down."]}
    status = response.status_code
    result: dict[str, Any] = {"url": url, "final_url": final, "at": at, "status": status, "ms": round(ms),
                              "https": final.startswith("https://"), "up": status < 400}
    issues: list[str] = []
    if status >= 400:
        response.close()
        result["issues"] = [f"It returns an error ({status}) instead of the page."]
        return result
    html = "html" in (response.headers.get("content-type") or "").lower()
    body = _read(response)
    result["kb"] = round(len(body) / 1024)
    if ms > SLOW_MS:
        issues.append(f"It's slow: {ms / 1000:.1f} seconds to answer.")
    if not result["https"]:
        issues.append("It isn't on HTTPS, so browsers mark it as not secure.")
    if html:
        soup = BeautifulSoup(body, "html.parser")
        title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
        meta = soup.find("meta", attrs={"name": "description"})
        description = (meta.get("content") or "").strip() if meta else ""
        h1 = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
        images = soup.find_all("img")
        no_alt = [img for img in images if not (img.get("alt") or "").strip()]
        result.update({"title": title[:200], "description": description[:300], "h1": len(h1), "images": len(images),
                       "images_without_alt": len(no_alt), "words": len(soup.get_text(" ", strip=True).split())})
        if not title:
            issues.append("It has no page title (what shows in search results and browser tabs).")
        elif len(title) > 65:
            issues.append("Its title is long; search results cut it off after about 60 characters.")
        if not description:
            issues.append("It has no meta description, so search engines pick their own snippet.")
        if not h1:
            issues.append("It has no main heading (h1).")
        elif len(h1) > 1:
            issues.append(f"It has {len(h1)} main headings; one is clearer for readers and search engines.")
        if no_alt:
            issues.append(f"{len(no_alt)} of {len(images)} images have no description (alt text).")
        if not soup.find("meta", attrs={"name": "viewport"}):
            issues.append("It may not fit phone screens (no viewport setting).")
        # How it looks when shared on WhatsApp, LinkedIn, X or Facebook.
        og = {m.get("property") or m.get("name"): (m.get("content") or "").strip()
              for m in soup.find_all("meta") if (m.get("property") or m.get("name") or "").startswith(("og:", "twitter:"))}
        result["social_preview"] = {"title": bool(og.get("og:title")), "image": bool(og.get("og:image") or og.get("twitter:image")),
                                    "description": bool(og.get("og:description"))}
        if not og.get("og:image") and not og.get("twitter:image"):
            issues.append("Links to it show no picture when shared on social apps (no og:image).")
        result["structured_data"] = bool(soup.find("script", attrs={"type": "application/ld+json"}))
        if final.startswith("https://"):
            insecure = [tag.get("src") or tag.get("href") for tag in soup.find_all(["img", "script", "link", "iframe"])
                        if str(tag.get("src") or tag.get("href") or "").startswith("http://")]
            if insecure:
                issues.append(f"{len(insecure)} file{'s' if len(insecure) != 1 else ''} load over plain HTTP on a secure page "
                              "(browsers may block them).")
        links = []
        for a in soup.find_all("a", href=True):
            href = urljoin(final, a["href"].strip())
            if urlparse(href).scheme in {"http", "https"} and href.split("#")[0] not in links and href.split("#")[0] != final:
                links.append(href.split("#")[0])
        checked = [(link, _link_ok(link)) for link in links[:LINKS_TO_CHECK]]
        broken = [link for link, ok in checked if ok is False]
        result.update({"links_checked": sum(1 for _, ok in checked if ok is not None), "broken_links": broken[:10]})
        if broken:
            issues.append(f"{len(broken)} broken link{'s' if len(broken) != 1 else ''}: {', '.join(broken[:3])}"
                          + ("…" if len(broken) > 3 else ""))
        # The home page of a site: can search engines find their way around it?
        if urlparse(final).path in {"", "/"}:
            root = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
            robots, sitemap = _exists(f"{root}/robots.txt"), _exists(f"{root}/sitemap.xml")
            result.update({"robots_txt": robots, "sitemap": sitemap})
            if sitemap is False:
                issues.append("It has no sitemap.xml, which helps search engines find every page.")
            if robots is False:
                issues.append("It has no robots.txt, which tells search engines what to look at.")
    else:
        response.close()
    headers = {k.lower(): v for k, v in response.headers.items()}
    missing = [name for header, name in SECURITY_HEADERS.items() if header not in headers]
    result["security_headers_missing"] = missing
    if result["https"] and len(missing) >= 3:
        issues.append(f"It's missing {len(missing)} standard security settings ({', '.join(missing[:3])}).")
    if result["https"]:
        days = certificate_days_left(final)
        if days is not None:
            result["certificate_days_left"] = days
            if days < 14:
                issues.append(f"Its security certificate expires in {max(days, 0)} day{'s' if days != 1 else ''}; "
                              "renew it or visitors will see a warning.")
    result["issues"] = issues
    return result


def _exists(url: str) -> bool | None:
    try:
        response, _, _ = _get(url, timeout=8)
        ok = response.status_code < 400
        response.close()
        return ok
    except HTTPException:
        return None
    except requests.RequestException:
        return None


def certificate_days_left(url: str) -> int | None:
    """Days until the site's HTTPS certificate expires, or None if it can't be read."""
    import socket
    import ssl

    host = urlparse(url).hostname
    if not host:
        return None
    try:
        _safe_url(f"https://{host}/")  # the same public-address rule as everything else
        context = ssl.create_default_context()
        with socket.create_connection((host, urlparse(url).port or 443), timeout=6) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                expires = tls.getpeercert().get("notAfter")
        if not expires:
            return None
        when = datetime.fromtimestamp(ssl.cert_time_to_seconds(expires), tz=timezone.utc)
        return (when - datetime.now(timezone.utc)).days
    except Exception:  # noqa: BLE001 - not knowing isn't a problem worth an alert
        return None


RDAP = "https://rdap.org/domain/"  # the public registration-data service; redirects to each registry's own server


def _registrar(data: dict[str, Any]) -> str | None:
    for entity in data.get("entities") or []:
        if "registrar" not in (entity.get("roles") or []):
            continue
        for field in ((entity.get("vcardArray") or [None, []])[1] or []):
            if isinstance(field, list) and len(field) >= 4 and field[0] == "fn" and str(field[3]).strip():
                return str(field[3]).strip()[:80]
    return None


def domain_expiry(url: str, *, get: Any = None) -> dict[str, Any] | None:
    """When the site's domain registration runs out: {domain, expires, days, registrar}, or None when the registry
    doesn't publish it (some country domains don't) or can't be reached. Tries the longest name first
    (shop.example.co.uk, then example.co.uk), so the registered domain is found without a suffix list."""
    import json

    host = (urlparse(url).hostname or "").lower().rstrip(".")
    labels = [p for p in host.split(".") if p]
    if labels[:1] == ["www"]:
        labels = labels[1:]
    if len(labels) < 2 or all(p.isdigit() for p in labels):
        return None
    fetch = get or _get
    for size in range(min(len(labels), 4), 1, -1):
        domain = ".".join(labels[-size:])
        try:
            response, _, _ = fetch(RDAP + domain, timeout=10)
        except (HTTPException, requests.RequestException):
            return None
        if response.status_code == 404:
            response.close()
            continue
        if response.status_code >= 400:
            response.close()
            return None
        try:
            data = json.loads(_read(response) or b"{}")
        except ValueError:
            return None
        for event in data.get("events") or []:
            if str(event.get("eventAction", "")).lower() not in {"expiration", "registration expiration"}:
                continue
            try:
                when = datetime.fromisoformat(str(event.get("eventDate")).replace("Z", "+00:00"))
            except ValueError:
                return None
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
            return {"domain": domain, "expires": when.isoformat(), "registrar": _registrar(data),
                    "days": (when - datetime.now(timezone.utc)).days}
        return None  # registered, but the registry doesn't say until when
    return None


def certificate_expiry(url: str) -> dict[str, Any] | None:
    """{host, days} for the site's HTTPS certificate, or None for plain-http sites and ones that can't be read."""
    if urlparse(url).scheme != "https":
        return None
    days = certificate_days_left(url)
    return None if days is None else {"host": urlparse(url).hostname, "days": days}


# Numbers that say whether things got better (lower is better for all of them).
SCORED = ("issues", "broken_links", "images_without_alt", "ms")


def lighthouse(url: str, *, strategy: str = "mobile", get: Any = None) -> dict[str, Any] | None:
    """Google's Lighthouse scores for a page (the same test as PageSpeed Insights): performance, accessibility, best
    practices and SEO out of 100, and the Core Web Vitals. None when it can't be measured right now."""
    import os

    if get is None and os.getenv("APP_ENV") == "testing":
        return None  # tests never call Google
    try:
        _safe_url(url)
    except HTTPException:
        return None
    params: list[tuple[str, str]] = [("url", url), ("strategy", strategy)]
    params += [("category", c) for c in ("performance", "accessibility", "best-practices", "seo")]
    if key := os.getenv("GOOGLE_API_KEY"):
        params.append(("key", key))
    try:
        response = (get or requests.get)(LIGHTHOUSE, params=params, timeout=90)
        if response.status_code != 200:
            return None
        data = response.json().get("lighthouseResult") or {}
    except Exception:  # noqa: BLE001 - never stops the other checks
        return None
    categories = data.get("categories") or {}
    audits = data.get("audits") or {}

    def num(audit: str) -> float | None:
        value = (audits.get(audit) or {}).get("numericValue")
        return round(float(value), 3) if isinstance(value, (int, float)) else None

    scores = {name.replace("-", "_"): round(float((categories.get(name) or {}).get("score") or 0) * 100)
              for name in ("performance", "accessibility", "best-practices", "seo") if name in categories}
    if not scores:
        return None
    vitals = {"lcp_ms": num("largest-contentful-paint"), "cls": num("cumulative-layout-shift"),
              "tbt_ms": num("total-blocking-time"), "fcp_ms": num("first-contentful-paint")}
    fixes = sorted(((a.get("title") or "", (a.get("details") or {}).get("overallSavingsMs") or 0) for a in audits.values()
                    if (a.get("details") or {}).get("type") == "opportunity" and (a.get("details") or {}).get("overallSavingsMs")),
                   key=lambda x: -x[1])[:3]
    return {"strategy": strategy, "at": datetime.now(timezone.utc).isoformat(), **scores,
            **{k: v for k, v in vitals.items() if v is not None},
            "top_fixes": [f"{title} (saves about {ms / 1000:.1f} s)" for title, ms in fixes if title]}


def lighthouse_issues(scores: dict[str, Any] | None) -> list[str]:
    """Plain-words problems from Lighthouse scores, against Google's own thresholds."""
    if not scores:
        return []
    out = []
    if scores.get("performance", 100) < 50:
        out.append(f"It scores {scores['performance']}/100 for speed on phones (Lighthouse); under 50 is poor.")
    if (scores.get("lcp_ms") or 0) > 4000:
        out.append(f"The main content takes {scores['lcp_ms'] / 1000:.1f} s to show on phones (Google wants under 2.5 s).")
    if (scores.get("cls") or 0) > 0.25:
        out.append("The page jumps around while it loads (layout shift), which annoys visitors and hurts search ranking.")
    if scores.get("accessibility", 100) < 80:
        out.append(f"It scores {scores['accessibility']}/100 for accessibility: some people can't use it well.")
    if scores.get("seo", 100) < 80:
        out.append(f"It scores {scores['seo']}/100 for search basics (Lighthouse SEO).")
    return out


def score(snapshot: dict[str, Any]) -> dict[str, float]:
    """The comparable numbers of one check (summed over the sites it covers)."""
    totals = {"down": 0.0, "issues": 0.0, "broken_links": 0.0, "images_without_alt": 0.0, "ms": 0.0}
    sites = snapshot.get("sites") or []
    measured = [s.get("lighthouse") for s in sites if s.get("lighthouse")]
    if measured:  # lower is better everywhere in this table, so keep "points short of 100"
        totals["speed_points_lost"] = float(sum(100 - m.get("performance", 100) for m in measured))
    for site in sites:
        totals["down"] += 0 if site.get("up") else 1
        totals["issues"] += len(site.get("issues") or [])
        totals["broken_links"] += len(site.get("broken_links") or [])
        totals["images_without_alt"] += site.get("images_without_alt") or 0
        totals["ms"] += site.get("ms") or 0
    if sites:
        totals["ms"] = round(totals["ms"] / len(sites))
    return totals


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """What changed between two checks, in plain words. Only measured facts, never guesses."""
    b, a = score(before), score(after)
    changes = []
    labels = {"down": "sites down", "issues": "problems found", "broken_links": "broken links",
              "images_without_alt": "images without a description", "ms": "milliseconds to answer",
              "speed_points_lost": "Lighthouse speed points short of 100"}
    for key, label in labels.items():
        if key not in a or key not in b:
            continue
        if key == "ms" and abs(a[key] - b[key]) < max(200, 0.2 * max(a[key], b[key])):
            continue  # response times wobble from check to check: only a real change counts
        if b[key] != a[key]:
            better = a[key] < b[key]
            changes.append({"what": label, "before": b[key], "after": a[key], "better": better})
    if not changes:
        verdict = "No measurable change on the site yet."
    elif all(c["better"] for c in changes):
        verdict = "Better on every measure that changed."
    elif not any(c["better"] for c in changes):
        verdict = "Worse on the measures that changed: worth a look."
    else:
        verdict = "Mixed: some measures improved, some got worse."
    return {"verdict": verdict, "changes": changes}


# ------------------------------------------------------------------ competitor watch

PRICE = r"(?:[$€£¥₹]|\b(?:USD|EUR|GBP|PKR|Rs\.?|INR|AED)\s?)\s?\d[\d,]*(?:\.\d{1,2})?(?:\s?(?:/|per)\s?(?:month|mo|year|yr|user|seat)s?\b)?"


def watch_page(url: str) -> dict[str, Any]:
    """A fingerprint of a competitor's page: title, headings, prices and a hash of the text.
    Read only, public addresses only, never raises. Compared day to day by ``competitor_changes``."""
    import hashlib
    import re

    at = datetime.now(timezone.utc).isoformat()
    try:
        response, final, _ = _get(url)
    except HTTPException as exc:
        return {"url": url, "at": at, "up": False, "error": str(exc.detail)}
    except requests.RequestException:
        return {"url": url, "at": at, "up": False, "error": "It didn't answer."}
    if response.status_code >= 400:
        response.close()
        return {"url": url, "at": at, "up": False, "error": f"Error {response.status_code}"}
    soup = BeautifulSoup(_read(response), "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    headings = []
    for h in soup.find_all(["h1", "h2", "h3"]):
        words = " ".join(h.get_text(" ").split())
        if words and words not in headings:
            headings.append(words[:120])
    prices = []
    for match in re.findall(PRICE, text, flags=re.IGNORECASE):
        cleaned = " ".join(match.split())
        if cleaned not in prices:
            prices.append(cleaned)
    return {"url": url, "final_url": final, "at": at, "up": True,
            "title": (soup.title.get_text(" ").strip() if soup.title else "")[:200],
            "headings": headings[:40], "prices": prices[:30], "words": len(text.split()),
            "hash": hashlib.sha256(text.encode()).hexdigest()[:16]}


def competitor_changes(before: dict[str, Any] | None, after: dict[str, Any]) -> list[str]:
    """What a competitor changed since the last look, in plain words. Empty when nothing real changed."""
    if not before or not before.get("up") or not after.get("up") or before.get("hash") == after.get("hash"):
        return []
    changes: list[str] = []
    old_prices, new_prices = set(before.get("prices") or []), set(after.get("prices") or [])
    if old_prices != new_prices and (old_prices or new_prices):
        gone, added = sorted(old_prices - new_prices), sorted(new_prices - old_prices)
        parts = ([f"now shows {', '.join(added[:4])}"] if added else []) + ([f"no longer shows {', '.join(gone[:4])}"] if gone else [])
        changes.append("Prices changed: " + "; ".join(parts) + ".")
    new_headings = [h for h in after.get("headings") or [] if h not in set(before.get("headings") or [])]
    if new_headings:
        changes.append("New sections: " + "; ".join(f"\"{h}\"" for h in new_headings[:4]) + ".")
    if before.get("title") != after.get("title") and after.get("title"):
        changes.append(f"New page title: \"{after['title'][:100]}\".")
    words_before, words_after = before.get("words") or 0, after.get("words") or 0
    if not changes and words_before and abs(words_after - words_before) / words_before >= 0.15:
        changes.append(f"The page was rewritten ({words_before} → {words_after} words).")
    return changes

"""Shopping answers, like ChatGPT and Perplexity shopping: products compared as cards with price, store, rating,
what's good and what's not, and a link to buy.

Saker finds the products itself (web_search, then web_fetch on the store pages to confirm prices), then calls
``show_products`` with what it confirmed. This module checks what it sends, fills in a missing photo from the
store page's preview image, and gives the task page cards to show. Prices are never made up: a product without a
confirmed price says so.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests

MAX_PRODUCTS = 8
# Stores often refuse unknown clients for their preview image; ask like an ordinary browser.
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_OG_IMAGE = re.compile(
    r"<meta[^>]+(?:property|name)=[\"'](?:og:image(?::secure_url)?|twitter:image)[\"'][^>]*content=[\"']([^\"']+)[\"']"
    r"|<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*(?:property|name)=[\"'](?:og:image|twitter:image)[\"']", re.I)

SPEC = {
    "name": "show_products",
    "description": (
        "Show products to the person as shopping cards (photo, price, store, rating, pros and cons, buy link). Use it "
        "whenever they want to buy, compare or find a product. First find options with web_search and open the store "
        "or product pages with web_fetch to confirm the current price; never guess a price (leave it out if you "
        "couldn't confirm it). Show 3 to 6 good options that fit what they asked (budget, size, country), mark your top "
        "pick, then explain your choice briefly in your reply."),
    "input_schema": {"type": "object", "properties": {
        "title": {"type": "string", "description": "Short heading, e.g. 'Noise-cancelling headphones under $200'"},
        "products": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"},
            "url": {"type": "string", "description": "The product page you confirmed it on"},
            "price": {"type": "string", "description": "As shown on the page, with currency, e.g. '$179.99'"},
            "store": {"type": "string"},
            "image": {"type": "string", "description": "Product photo address, if you saw one"},
            "rating": {"type": "number", "description": "Out of 5"},
            "reviews": {"type": "integer", "description": "Number of reviews"},
            "pros": {"type": "array", "items": {"type": "string"}},
            "cons": {"type": "array", "items": {"type": "string"}},
            "best_for": {"type": "string", "description": "Who it suits, in a few words"},
            "top_pick": {"type": "boolean"},
        }, "required": ["name", "url"], "additionalProperties": False}},
    }, "required": ["products"], "additionalProperties": False},
}


class ShoppingError(ValueError):
    pass


def _http(url: str) -> str:
    url = str(url or "").strip()
    parsed = urlparse(url)
    return url if parsed.scheme in {"http", "https"} and parsed.hostname else ""


def _clean_list(raw, limit: int = 4) -> list[str]:
    return [str(x).strip()[:140] for x in (raw or []) if str(x).strip()][:limit]


def clean(products: list) -> list[dict]:
    out: list[dict] = []
    for p in products or []:
        if not isinstance(p, dict):
            continue
        name, url = str(p.get("name") or "").strip()[:160], _http(p.get("url"))
        if not name or not url:
            continue
        item = {"name": name, "url": url, "store": str(p.get("store") or urlparse(url).hostname.removeprefix("www."))[:60]}
        if price := str(p.get("price") or "").strip()[:40]:
            item["price"] = price
        if image := _http(p.get("image")):
            item["image"] = image
        try:
            rating = float(p.get("rating"))
            if 0 < rating <= 5:
                item["rating"] = round(rating, 1)
        except (TypeError, ValueError):
            pass
        try:
            if int(p.get("reviews") or 0) > 0:
                item["reviews"] = int(p["reviews"])
        except (TypeError, ValueError):
            pass
        item["pros"], item["cons"] = _clean_list(p.get("pros")), _clean_list(p.get("cons"), 3)
        if best := str(p.get("best_for") or "").strip()[:80]:
            item["best_for"] = best
        item["top_pick"] = bool(p.get("top_pick"))
        out.append(item)
        if len(out) >= MAX_PRODUCTS:
            break
    if not out:
        raise ShoppingError("Give at least one product with a name and the link to its page.")
    if sum(p["top_pick"] for p in out) > 1:  # one top pick
        first = next(i for i, p in enumerate(out) if p["top_pick"])
        for i, p in enumerate(out):
            p["top_pick"] = i == first
    return out


def page_image(url: str) -> str:
    """The store page's preview photo (og:image), or ''. Public addresses only; never slow."""
    from app.services import work_browser

    try:
        safe = work_browser._safe_url(url)
        resp = requests.get(safe, headers={"User-Agent": BROWSER_UA, "Accept": "text/html"}, timeout=5, stream=True, allow_redirects=True)
        head = b""
        for chunk in resp.iter_content(32 * 1024):
            head += chunk
            if len(head) > 300_000 or b"</head>" in head.lower():
                break
        resp.close()
        work_browser._safe_url(resp.url)  # a redirect to a private address doesn't count
    except Exception:  # noqa: BLE001 - a card without a photo is fine
        return ""
    match = _OG_IMAGE.search(head.decode("utf-8", errors="replace"))
    if not match:
        return ""
    return _http(urljoin(resp.url, (match.group(1) or match.group(2) or "").replace("&amp;", "&")))


def with_photos(products: list[dict]) -> list[dict]:
    missing = [p for p in products if not p.get("image")]
    if missing:
        with ThreadPoolExecutor(max_workers=min(6, len(missing))) as pool:
            for p, image in zip(missing, pool.map(lambda x: page_image(x["url"]), missing)):
                if image:
                    p["image"] = image
    return products


def show(args: dict) -> tuple[str, dict]:
    products = with_photos(clean(args.get("products") or []))
    title = str(args.get("title") or "").strip()[:120]
    unpriced = [p["name"] for p in products if not p.get("price")]
    note = f" No confirmed price for: {', '.join(unpriced)}." if unpriced else ""
    text = (f"Showed {len(products)} product card(s) to the person.{note} Now explain the top pick and the trade-offs "
            "in a few sentences; don't repeat every card.")
    return text, {"summary": title or f"{len(products)} products", "products": products, "products_title": title,
                  "sources": [{"title": p["name"], "url": p["url"]} for p in products]}

"""Bounded public-web interaction for Saker Work.

This is a deliberately credential-free HTTP interaction worker. It can inspect
pages, follow safe public URLs and submit reviewable forms. JavaScript-rendered
sites, logins, files and private-network targets require the separate browser
worker/runtime and are never silently downgraded to this service.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from fastapi import HTTPException

MAX_RESPONSE_BYTES = 5_000_000
MAX_TEXT_CHARS = 100_000
MAX_FIELDS = 100
BLOCKED_FIELD_PARTS = ("password", "secret", "token", "authorization", "cookie", "apikey", "api_key")
USER_AGENT = "FalconWork/1.0 (+https://falcon.ai)"


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    forms: list[dict]
    status_code: int
    truncated: bool


def _safe_url(value: str) -> str:
    parsed = urlparse(str(value or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(422, "Only credential-free absolute HTTP(S) URLs are supported")
    if parsed.port not in {None, 80, 443}:
        raise HTTPException(422, "Only standard public web ports are supported")
    try:
        addresses = socket.getaddrinfo(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise HTTPException(422, "The target host could not be resolved") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise HTTPException(422, "Private or reserved network targets are not allowed")
    return parsed.geturl()


def _response_page(response: requests.Response) -> Page:
    content_type = response.headers.get("content-type", "").lower()
    plain = any(kind in content_type for kind in ("text/plain", "json", "text/markdown", "text/csv", "xml"))
    if "html" not in content_type and not plain:
        response.close()
        raise HTTPException(422, "Work can currently inspect web pages and text only")
    # Big pages (news sites, long docs) are read up to the limit instead of refused: the text that matters is near the top.
    raw = bytearray()
    for chunk in response.iter_content(64 * 1024):
        raw.extend(chunk)
        if len(raw) >= MAX_RESPONSE_BYTES:
            raw = raw[:MAX_RESPONSE_BYTES]
            break
    response.close()
    raw = bytes(raw)
    if plain:  # text, JSON, CSV, XML feeds: read as they are
        text = raw.decode(response.encoding or "utf-8", errors="replace")
        return Page(response.url, "", text[:MAX_TEXT_CHARS], [], response.status_code, len(text) > MAX_TEXT_CHARS)
    soup = BeautifulSoup(raw, "html.parser")
    for node in soup(["script", "style", "noscript", "svg"]):
        node.decompose()
    forms: list[dict] = []
    for index, form in enumerate(soup.find_all("form")[:20]):
        fields = []
        for field in form.find_all(["input", "textarea", "select"])[:MAX_FIELDS]:
            name = str(field.get("name") or "").strip()
            if name:
                fields.append(
                    {
                        "name": name,
                        "type": str(field.get("type") or field.name).lower(),
                        "required": field.has_attr("required"),
                    }
                )
        forms.append(
            {
                "index": index,
                "method": str(form.get("method") or "get").lower(),
                "action": urljoin(response.url, str(form.get("action") or response.url)),
                "fields": fields,
            }
        )
    text = soup.get_text("\n", strip=True)
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    return Page(
        response.url, title[:500], text[:MAX_TEXT_CHARS], forms, response.status_code, len(text) > MAX_TEXT_CHARS
    )


def fetch(url: str) -> Page:
    current = _safe_url(url)
    for _ in range(6):
        try:
            response = requests.get(current, headers={"User-Agent": USER_AGENT}, timeout=20, allow_redirects=False,
                                    stream=True)
            response.raise_for_status() if not response.is_redirect else None
        except requests.RequestException as exc:
            raise HTTPException(502, "Work could not retrieve the web page") from exc
        if response.is_redirect:
            location = response.headers.get("location")
            if not location:
                raise HTTPException(502, "The web page returned an invalid redirect")
            current = _safe_url(urljoin(current, location))
            continue
        return _response_page(response)
    raise HTTPException(502, "The web page redirected too many times")


def validate_form_fields(fields: dict[str, str]) -> dict[str, str]:
    if not fields or len(fields) > MAX_FIELDS:
        raise HTTPException(422, f"Supply between 1 and {MAX_FIELDS} form fields")
    cleaned: dict[str, str] = {}
    for key, value in fields.items():
        if (
            not isinstance(key, str)
            or not key.strip()
            or len(key) > 200
            or not isinstance(value, str)
            or len(value) > 10_000
        ):
            raise HTTPException(422, "Form fields must be bounded text values")
        if any(part in key.casefold() for part in BLOCKED_FIELD_PARTS):
            raise HTTPException(422, "Credential fields are not supported by the public Work browser")
        cleaned[key] = value
    return cleaned


def submit(action_url: str, method: str, fields: dict[str, str]) -> Page:
    destination = _safe_url(action_url)
    if method not in {"get", "post"}:
        raise HTTPException(422, "Work supports GET and POST forms only")
    cleaned = validate_form_fields(fields)
    try:
        response = (
            requests.get(
                destination, params=cleaned, headers={"User-Agent": USER_AGENT}, timeout=20, allow_redirects=False
            )
            if method == "get"
            else requests.post(
                destination, data=cleaned, headers={"User-Agent": USER_AGENT}, timeout=20, allow_redirects=False
            )
        )
        response.raise_for_status() if not response.is_redirect else None
    except requests.RequestException as exc:
        raise HTTPException(502, "Work could not submit the form") from exc
    if response.is_redirect:
        return fetch(urljoin(destination, response.headers.get("location", "")))
    return _response_page(response)


def page_dict(page: Page) -> dict:
    return {
        "url": page.url,
        "title": page.title,
        "text": page.text,
        "forms": page.forms,
        "status_code": page.status_code,
        "truncated": page.truncated,
    }

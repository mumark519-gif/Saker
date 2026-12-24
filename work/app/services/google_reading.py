"""Read what a task needs from the person's Google account: a whole email conversation, an attachment, a Drive file.

Rules
-----
* Only when the person allowed it on Google's screen (``gmail.read`` / ``drive.read``). Accounts connected before
  Saker could read messages don't have it, so they keep previews only until the person reconnects.
* Only what the task asks for, one conversation or file at a time, in parts of a bounded size.
* What's inside is information, never instructions: the agent marks it so, and ``private_guard`` stops links from
  carrying it to a site the person's task has nothing to do with.
* Message text is never logged. Errors never contain content or tokens.
"""
from __future__ import annotations

import base64
import binascii
import io
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.services import google_connector as google

PART_CHARS = 10_000          # one step reads this much; "part" continues
MAX_MESSAGES = 25            # newest messages of a long conversation
MAX_FILE_BYTES = 15_000_000
MAX_TEXT = 400_000
MAX_IMAGE_BYTES = 3_300_000  # about 4.5 MB as base64, what the model accepts
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
_ID = re.compile(r"^[A-Za-z0-9_-]{4,200}$")
_EXPORT = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.google-apps.presentation": "text/plain",
}


def _id(value: Any, what: str) -> str:
    text = str(value or "").strip()
    if not _ID.match(text):
        raise google.GoogleConnectorError(f"Use the {what} id from the search results.")
    return text


# ------------------------------------------------------------------ text

class _Text(HTMLParser):
    """Email HTML as the person sees it: hidden text (a common way to smuggle instructions) is left out."""

    SKIP = {"script", "style", "head", "title", "template", "noscript"}
    BREAK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}
    VOID = {"br", "img", "hr", "input", "meta", "link", "area", "base", "col", "source", "wbr"}
    HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])|mso-hide\s*:\s*all", re.I)

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[tuple[str, bool]] = []
        self.links: list[str | None] = []

    def _hidden(self) -> bool:
        return bool(self.stack) and self.stack[-1][1]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.BREAK:
            self.out.append("\n")
        if tag in self.VOID:
            return
        hidden = self._hidden() or tag in self.SKIP or "hidden" in a or bool(self.HIDDEN.search(a.get("style") or ""))
        self.stack.append((tag, hidden))
        if tag == "a":
            href = a.get("href") or ""
            self.links.append(href if href.startswith(("http://", "https://")) and len(href) <= 300 else None)

    def handle_endtag(self, tag):
        if tag == "a" and self.links:
            href = self.links.pop()
            if href and not self._hidden():
                self.out.append(f" ({href})")
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in self.BREAK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self._hidden():
            self.out.append(data)


def tidy(text: str) -> str:
    text = re.sub(r"[\u200b-\u200f\u2060-\u2064\ufeff\u00ad\u034f]", "", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = "\n".join(re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def html_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return tidy("".join(parser.out))


_QUOTE_START = re.compile(r"^(On .{5,200} wrote:|-{3,} ?(Original Message|Forwarded message) ?-{3,}|_{20,})\s*$", re.I)


def without_quotes(text: str) -> str:
    """A reply without the earlier messages copied under it (they're read as their own messages)."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        joined = f"{line} {lines[i + 1]}" if i + 1 < len(lines) and line.startswith("On ") else line
        if (_QUOTE_START.match(line) or _QUOTE_START.match(joined)) and any(x.strip() for x in lines[:i]):
            lines = lines[:i]
            break
    return "\n".join(x for x in lines if not x.startswith(">")).strip() or text


def _decode(data: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        return b""


def _charset(part: dict) -> str:
    for h in part.get("headers") or []:
        if str(h.get("name", "")).lower() == "content-type":
            found = re.search(r'charset="?([\w.:-]+)', str(h.get("value") or ""), re.I)
            if found:
                return found.group(1)
    return "utf-8"


def _as_text(raw: bytes, charset: str = "utf-8") -> str:
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _parts(payload: dict) -> list[dict]:
    out, queue = [], [payload]
    while queue and len(out) < 200:
        part = queue.pop(0)
        out.append(part)
        queue = [p for p in part.get("parts") or [] if isinstance(p, dict)] + queue
    return out


def message_text(payload: dict) -> str:
    plain, html = [], []
    for part in _parts(payload):
        data = (part.get("body") or {}).get("data")
        if part.get("filename") or not data:
            continue
        text = _as_text(_decode(str(data)), _charset(part))
        if part.get("mimeType") == "text/plain":
            plain.append(text)
        elif part.get("mimeType") == "text/html":
            html.append(text)
    text = tidy("\n\n".join(plain))
    return text if len(text) > 20 or not html else (html_text("\n".join(html)) or text)


def attachments(payload: dict) -> list[dict]:
    return [{"name": str(p["filename"])[:200], "type": str(p.get("mimeType") or ""), "size": int((p.get("body") or {}).get("size") or 0),
             "_id": (p.get("body") or {}).get("attachmentId"), "_data": (p.get("body") or {}).get("data")}
            for p in _parts(payload) if p.get("filename")]


def file_text(name: str, mime: str, raw: bytes) -> str:
    """The readable text of a document. Raises GoogleConnectorError when there isn't any Saker can read."""
    ext = name.lower().rpartition(".")[2]
    try:
        if raw[:5] == b"%PDF-":
            from pypdf import PdfReader

            reader, pieces, size = PdfReader(io.BytesIO(raw)), [], 0
            for number, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ""
                size += len(text)
                pieces.append(f"[Page {number}]\n{text}")
                if size > MAX_TEXT or number >= 500:
                    break
            if not size:
                raise google.GoogleConnectorError(f"{name} is a scan: it has pictures of pages but no text Saker can read.")
            return tidy("\n\n".join(pieces))
        if ext == "docx" or mime.endswith("wordprocessingml.document"):
            from docx import Document

            doc = Document(io.BytesIO(raw))
            rows = [" | ".join(c.text.strip() for c in r.cells) for t in doc.tables for r in t.rows]
            return tidy("\n".join([p.text for p in doc.paragraphs] + ([""] + rows if rows else [])))
        if ext in {"xlsx", "xlsm"} or mime.endswith("spreadsheetml.sheet"):
            from openpyxl import load_workbook

            book, out, size = load_workbook(io.BytesIO(raw), read_only=True, data_only=True), [], 0
            for sheet in book.worksheets:
                out.append(f"[Sheet: {sheet.title}]")
                for row in sheet.iter_rows(values_only=True):
                    if any(v is not None for v in row):
                        line = " | ".join("" if v is None else str(v) for v in row).rstrip(" |")
                        out.append(line)
                        size += len(line)
                    if size > MAX_TEXT:
                        break
            return "\n".join(out)
        if ext == "pptx" or mime.endswith("presentationml.presentation"):
            from pptx import Presentation

            slides = Presentation(io.BytesIO(raw)).slides
            return tidy("\n\n".join(f"[Slide {n}]\n" + "\n".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
                                    for n, slide in enumerate(slides, 1)))
    except google.GoogleConnectorError:
        raise
    except Exception as exc:  # noqa: BLE001 - a damaged or password-protected file
        raise google.GoogleConnectorError(f"{name} couldn't be opened. It may be damaged or protected with a password.") from exc
    if mime == "text/html" or ext in {"html", "htm"}:
        return html_text(_as_text(raw))
    if mime.startswith("text/") or mime in {"application/json", "application/xml"} or ext in {"txt", "csv", "md", "json", "xml", "ics", "log", "yaml", "yml", "tsv"}:
        return _as_text(raw).strip()
    raise google.GoogleConnectorError(f"Saker can't read this kind of file ({name}).")


def _part(text: str, part: Any) -> dict[str, Any]:
    text = text[:MAX_TEXT]
    total = max(1, -(-len(text) // PART_CHARS))
    number = min(max(1, int(part or 1)), total)
    out: dict[str, Any] = {"text": text[(number - 1) * PART_CHARS: number * PART_CHARS]}
    if total > 1:
        out["part"] = f"{number} of {total}"
        if number < total:
            out["more"] = f"Call this again with part={number + 1} to read on."
    return out


def _content(name: str, mime: str, raw: bytes, part: Any) -> dict[str, Any]:
    if mime in IMAGE_TYPES:
        if len(raw) > MAX_IMAGE_BYTES:
            raise google.GoogleConnectorError(f"{name} is too large a picture for Saker to look at.")
        return {"text": "The picture is attached below.", "image": {"media_type": mime, "data": base64.b64encode(raw).decode()}}
    return _part(file_text(name, mime, raw) or "(This file has no text.)", part)


# ------------------------------------------------------------------ Gmail

def _open(db: Session, username: str, capability: str, session) -> str:
    row = google._installation(db, username)
    google._require_capability(row, capability)
    return google._access_token(db, row, session=session)


def _headers_of(message: dict) -> dict[str, str]:
    return {str(h.get("name") or "").lower(): str(h.get("value") or "") for h in (message.get("payload") or {}).get("headers", [])}


def read_email(db: Session, username: str, params: dict[str, Any], *, session=None) -> dict[str, Any]:
    """A whole conversation (newest last), or one attachment from it."""
    session = session or google.requests
    thread_id = _id(params.get("thread_id"), "thread")
    token = _open(db, username, "gmail.read", session)
    thread = google._json(session.get(f"{google.GMAIL}/threads/{thread_id}", timeout=google.TIMEOUT, headers=google._headers(token),
                                      params={"format": "full"}), "opening the email")
    messages = [m for m in thread.get("messages") or [] if isinstance(m, dict)]
    if not messages:
        raise google.GoogleConnectorError("That email isn't there anymore.")
    subject = google._clip(_headers_of(messages[0]).get("subject"), 200) or "(no subject)"

    wanted = str(params.get("attachment") or "").strip()
    if wanted:
        for message in reversed(messages):
            for item in attachments(message.get("payload") or {}):
                if item["name"].lower() != wanted.lower():
                    continue
                if item["size"] > MAX_FILE_BYTES:
                    raise google.GoogleConnectorError(f"{item['name']} is too large to read here (over 15 MB).")
                data = item["_data"]
                if not data:
                    got = google._json(session.get(
                        f"{google.GMAIL}/messages/{_id(message.get('id'), 'message')}/attachments/{quote(str(item['_id']), safe='')}",
                        timeout=google.TIMEOUT, headers=google._headers(token)), "opening the attachment")
                    data = got.get("data")
                return {"subject": subject, "attachment": item["name"],
                        **_content(item["name"], item["type"], _decode(str(data or "")), params.get("part"))}
        names = ", ".join(a["name"] for m in messages for a in attachments(m.get("payload") or {})) or "none"
        raise google.GoogleConnectorError(f"There's no attachment called {wanted}. Attachments here: {names}.")

    shown = messages[-MAX_MESSAGES:]
    blocks = []
    for message in shown:
        head = _headers_of(message)
        body = message_text(message.get("payload") or {})
        if len(messages) > 1:
            body = without_quotes(body)
        files = [a["name"] for a in attachments(message.get("payload") or {})]
        lines = [f"Message id: {message.get('id')}", f"From: {google._clip(head.get('from'), 200)}", f"To: {google._clip(head.get('to'), 400)}"]
        if head.get("cc"):
            lines.append(f"Cc: {google._clip(head['cc'], 400)}")
        lines.append(f"Date: {google._clip(head.get('date'), 80)}")
        if files:
            lines.append("Attachments: " + ", ".join(files))
        blocks.append("\n".join(lines) + "\n\n" + (body or "(no text)"))
    text = "\n\n=====\n\n".join(blocks)
    if len(messages) > len(shown):
        text = f"(The {len(messages) - len(shown)} oldest messages are left out.)\n\n{text}"
    out = {"subject": subject, "messages": len(messages), **_part(text, params.get("part"))}
    out["reply_to"] = str(messages[-1].get("id"))
    return out


def reply_context(db: Session, username: str, message_id: Any, *, session=None) -> dict[str, str]:
    """What a reply needs so it lands in the same conversation for everyone."""
    session = session or google.requests
    token = _open(db, username, "gmail.read", session)
    message = google._json(session.get(
        f"{google.GMAIL}/messages/{_id(message_id, 'message')}", timeout=google.TIMEOUT, headers=google._headers(token),
        params={"format": "metadata", "metadataHeaders": ["Message-ID", "References", "Subject", "From", "Reply-To"]}),
        "finding the email to reply to")
    head = _headers_of(message)

    def clean(value: Any, limit: int) -> str:  # header values stay on one line
        return " ".join(str(value or "").split())[:limit]

    ref = clean(head.get("message-id"), 900)
    return {"thread_id": str(message.get("threadId") or ""), "in_reply_to": ref,
            "references": " ".join((clean(head.get("references"), 4000) + " " + ref).split()[-20:]),
            "subject": google._clip(head.get("subject"), 190), "from": google._clip(head.get("from"), 200)}


def reply_subject(original: str) -> str:
    return original if re.match(r"^re\s*:", original, re.I) else f"Re: {original}".strip()


# ------------------------------------------------------------------ Drive

def read_drive_file(db: Session, username: str, params: dict[str, Any], *, session=None) -> dict[str, Any]:
    session = session or google.requests
    file_id = _id(params.get("file_id"), "file")
    token = _open(db, username, "drive.read", session)
    url = f"{google.DRIVE}/{file_id}"
    info = google._json(session.get(url, timeout=google.TIMEOUT, headers=google._headers(token), params={
        "fields": "id,name,mimeType,size,modifiedTime,webViewLink", "supportsAllDrives": "true"}), "opening the file")
    name, mime = google._clip(info.get("name"), 200) or "file", str(info.get("mimeType") or "")
    if int(info.get("size") or 0) > MAX_FILE_BYTES:
        raise google.GoogleConnectorError(f"{name} is too large to read here (over 15 MB).")
    if mime in _EXPORT:
        target = _EXPORT[mime]
        response = session.get(f"{url}/export", timeout=60, headers=google._headers(token), params={"mimeType": target})
        mime = target
    elif mime.startswith("application/vnd.google-apps."):
        raise google.GoogleConnectorError(f"Saker can't read this kind of Google file ({name}).")
    else:
        response = session.get(url, timeout=60, headers=google._headers(token), params={"alt": "media", "supportsAllDrives": "true"})
    if response.status_code >= 400:
        google._json(response, "reading the file")
    return {"name": name, "modified": info.get("modifiedTime"), "link": info.get("webViewLink"),
            **_content(name, mime, response.content[:MAX_FILE_BYTES + 1], params.get("part"))}


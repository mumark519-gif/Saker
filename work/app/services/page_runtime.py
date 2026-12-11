"""Pages that do things, like Claude's AI-powered artifacts: every web page Saker builds can call Saker's AI and keep
data between visits.

Inside a page:
    const answer = await saker.ask("Write a haiku about " + topic);
    await saker.storage.set("scores", JSON.stringify(scores));
    const saved = await saker.storage.get("scores");   // null when nothing is saved

Pages stay sandboxed (an opaque origin, no cookies): they reach these endpoints only with their own page token.
- AI answers only on the owner's private preview (a signed token that expires), and count toward the owner's plan.
  On a shared link it explains how to use it, so a stranger can never spend someone's plan.
- Storage is per page. The owner's preview reads and writes; a shared link can read, not change.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import EditableArtifact, PageData

AI_MODEL = "claude-haiku-5-5"
AI_MAX_PROMPT = 30_000
AI_MAX_TOKENS = 2_000
AI_PER_HOUR = 60
MAX_KEYS = 200
MAX_VALUE = 100_000
MAX_TOTAL = 2_000_000
_calls: dict[str, deque] = defaultdict(deque)


class PageError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def is_owner_view(token: str) -> bool:
    return token.startswith("pv.")


SDK = """<script>
(function () {
  var base = "/api/v1/public/pages/" + %(token)s;
  function call(path, body) {
    return fetch(base + path, { method: body === undefined ? "GET" : "POST", credentials: "omit",
      headers: body === undefined ? {} : { "Content-Type": "text/plain" }, body: body === undefined ? undefined : JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.detail || "Saker couldn't do that.");
        return d; }); });
  }
  window.saker = {
    /** Ask Saker's AI. Returns the answer as text. */
    ask: function (prompt, options) { return call("/ai", { prompt: String(prompt), system: options && options.system || "" }).then(function (d) { return d.text; }); },
    storage: {
      get: function (key) { return call("/data/" + encodeURIComponent(key)).then(function (d) { return d.value; }); },
      set: function (key, value) { return call("/data/" + encodeURIComponent(key), { value: String(value) }).then(function () { return true; }); },
      remove: function (key) { return call("/data/" + encodeURIComponent(key), { remove: true }).then(function () { return true; }); },
      keys: function () { return call("/data").then(function (d) { return d.keys; }); }
    }
  };
})();
</script>"""


def inject(html: str, token: str) -> str:
    """Put the saker SDK at the top of a page (before its own scripts run)."""
    import json

    script = SDK % {"token": json.dumps(token)}
    lower = html[:5000].lower()
    at = lower.find("<head>")
    if at != -1:
        return html[: at + 6] + script + html[at + 6:]
    at = lower.find("<html")
    if at != -1:
        end = html.find(">", at)
        return html[: end + 1] + script + html[end + 1:]
    return script + html


def ask(db: Session, row: EditableArtifact, token: str, prompt: str, system: str = "") -> str:
    from app.enterprise.billing import shared
    from app.services import agent_loop, work_usage

    if not is_owner_view(token):
        raise PageError(403, "This page's AI works when its owner opens it in Saker.")
    prompt = (prompt or "").strip()
    if not prompt:
        raise PageError(422, "Ask something first.")
    if len(prompt) > AI_MAX_PROMPT:
        raise PageError(413, "That's too long for one question.")
    recent = _calls[row.id]
    now = time.monotonic()
    while recent and now - recent[0] > 3600:
        recent.popleft()
    if len(recent) >= AI_PER_HOUR:
        raise PageError(429, "This page has asked a lot in the last hour. Try again a little later.")
    try:
        work_usage.require_task_available(db, row.username)
    except PermissionError as exc:
        raise PageError(429, str(exc)) from exc
    recent.append(now)
    reply = agent_loop.call_model(
        system=("You are the AI inside a small web app a person made with Saker. Answer the app's request directly, "
                "in exactly the format it asks for, with no preamble.\n" + (system or "")[:4000]).strip(),
        messages=[{"role": "user", "content": prompt}], tools=[], model=AI_MODEL, max_tokens=AI_MAX_TOKENS,
        on_text=lambda _chunk: None)
    model = reply.get("model_used") or AI_MODEL
    rate_in, rate_out = agent_loop._rates(model)
    cost = (int(reply.get("input_tokens") or 0) * rate_in + int(reply.get("output_tokens") or 0) * rate_out) / 1_000_000
    shared.report_usage(db, row.username, cost, f"page-ai:{uuid4().hex}", meta={"artifact": row.id, "kind": "page_ai"})
    return "".join(b.get("text", "") for b in reply.get("content") or [] if b.get("type") == "text").strip()


def keys(db: Session, row: EditableArtifact) -> list[str]:
    return [k for (k,) in db.query(PageData.key).filter(PageData.artifact_id == row.id).order_by(PageData.key).all()]


def get(db: Session, row: EditableArtifact, key: str) -> str | None:
    found = db.get(PageData, (row.id, key[:200]))
    return found.value if found else None


def put(db: Session, row: EditableArtifact, token: str, key: str, value: str | None) -> None:
    if not is_owner_view(token):
        raise PageError(403, "A shared page can read its saved data but not change it.")
    key = (key or "").strip()[:200]
    if not key:
        raise PageError(422, "Give the data a name.")
    found = db.get(PageData, (row.id, key))
    if value is None:
        if found is not None:
            db.delete(found)
            db.commit()
        return
    if len(value) > MAX_VALUE:
        raise PageError(413, "That's too much to save under one name (100 KB at most).")
    rows = db.query(PageData).filter(PageData.artifact_id == row.id).all()
    total = sum(len(r.value) for r in rows if r.key != key) + len(value)
    if total > MAX_TOTAL:
        raise PageError(413, "This page has saved as much as it can (2 MB).")
    if found is None:
        if len(rows) >= MAX_KEYS:
            raise PageError(413, "This page has saved as many things as it can (200).")
        db.add(PageData(artifact_id=row.id, key=key, value=value, updated_at=datetime.now(timezone.utc)))
    else:
        found.value, found.updated_at = value, datetime.now(timezone.utc)
    db.commit()


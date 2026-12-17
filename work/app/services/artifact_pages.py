"""Artifacts as real pages, like Claude's: a live preview while you work, and a link anyone can open when you share.

Pages are served from /api/v1/public/pages/<token> (and /p/<token>) with their own Content-Security-Policy:
`sandbox` gives every page an opaque origin, so a page's scripts can never reach the app, its storage or your
session. Private previews use short-lived signed tokens; a shared page uses a random token you can turn off.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import secrets
import time

import markdown as md
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import EditableArtifact

PREVIEW_SECONDS = 2 * 60 * 60
PAGE_CSP = ("sandbox allow-scripts allow-forms allow-popups allow-modals allow-popups-to-escape-sandbox; "
            "default-src * data: blob: 'unsafe-inline' 'unsafe-eval'; frame-ancestors 'self'")


def _sign(text: str) -> str:
    digest = hmac.new(settings.secret_key.encode(), f"artifact-page:{text}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:18]).decode().rstrip("=")


def preview_token(artifact_id: str, *, now: float | None = None) -> str:
    expires = int((now or time.time()) + PREVIEW_SECONDS)
    return f"pv.{artifact_id}.{expires}.{_sign(f'{artifact_id}.{expires}')}"


def share(db: Session, row: EditableArtifact, on: bool) -> str | None:
    row.share_token = secrets.token_urlsafe(18) if on else None
    db.commit()
    return row.share_token


def resolve(db: Session, token: str, *, now: float | None = None) -> EditableArtifact | None:
    if token.startswith("pv."):
        try:
            _, artifact_id, expires, signature = token.split(".", 3)
        except ValueError:
            return None
        if int(expires) < (now or time.time()) or not hmac.compare_digest(signature, _sign(f"{artifact_id}.{expires}")):
            return None
        return db.get(EditableArtifact, artifact_id)
    if len(token) < 16:
        return None
    return db.query(EditableArtifact).filter(EditableArtifact.share_token == token).first()


def render(row: EditableArtifact, token: str | None = None) -> str:
    """A website as it is (with window.saker added when a token is given); anything else as a clean, readable page."""
    content = row.content or ""
    if row.kind in {"sheet", "slides", "board", "motion"}:
        from app.services import live_files

        return remix_footer(live_files.page_html(row.kind, content, row.title or "Saker"), token)
    looks_html = content.lstrip()[:200].lower().startswith(("<!doctype", "<html")) or "<body" in content[:2000].lower()
    if row.kind == "website" or looks_html:
        if token:
            from app.services import page_runtime

            return page_runtime.inject(content, token)
        return content
    if row.kind == "code":
        body = f"<pre><code>{html.escape(content)}</code></pre>"
    else:
        # The page is sandboxed (its own opaque origin), so any HTML inside a document can't reach the app.
        body = md.markdown(content, extensions=["tables", "fenced_code", "sane_lists"])
    title = html.escape(row.title or "Saker")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; background: #faf9f5; color: #1f1e1d; font: 17px/1.7 ui-serif, Georgia, "Times New Roman", serif; }}
main {{ max-width: 760px; margin: 0 auto; padding: 56px 24px 96px; }}
h1, h2, h3 {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; line-height: 1.25; }}
h1 {{ font-size: 2rem; }} a {{ color: #16a074; }}
table {{ border-collapse: collapse; width: 100%; font: 15px/1.5 system-ui, sans-serif; }}
th, td {{ border: 1px solid #e3e1d9; padding: 8px 10px; text-align: left; }}
pre {{ background: #f0efe9; padding: 14px; border-radius: 10px; overflow: auto; font-size: 14px; }}
code {{ font-family: ui-monospace, Menlo, monospace; }}
@media (prefers-color-scheme: dark) {{ body {{ background: #262624; color: #f3f2ec; }} pre {{ background: #30302e; }} th, td {{ border-color: #393937; }} }}
</style></head><body><main><h1>{title}</h1>{body}</main></body></html>"""
    return remix_footer(page, token)


REMIX_CSS = ("position:fixed;right:14px;bottom:14px;z-index:2147483647;display:flex;gap:8px;align-items:center;"
             "padding:8px 12px;border-radius:999px;background:rgba(31,30,29,.92);color:#fff;font:13px/1.2 system-ui,"
             "sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.18)")


def remix_footer(html_text: str, token: str | None) -> str:
    """On a shared link: a small "Make your own copy" badge (like remixing on Claude). Not on private previews, and
    never on websites, which may be someone's real site."""
    if not token or token.startswith("pv."):
        return html_text
    badge = (f'<div style="{REMIX_CSS}">Made with Saker <a href="/#/copy/{html.escape(token)}" target="_top" '
             'style="color:#7fe0b5;font-weight:600;text-decoration:none">Make your own copy</a></div>')
    at = html_text.lower().rfind("</body>")
    return html_text[:at] + badge + html_text[at:] if at != -1 else html_text + badge

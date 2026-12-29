"""Artifacts as pages: a private live preview, and shared links anyone can open (see services/artifact_pages.py)."""
from __future__ import annotations

import html
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import artifact_pages, page_runtime
from app.services.editable_artifact_service import owned

router = APIRouter(tags=["pages"])


@router.post("/artifacts/editable/{artifact_id}/preview")
def preview(artifact_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = owned(db, current_user, artifact_id)
    return {"path": f"/api/v1/public/pages/{artifact_pages.preview_token(row.id)}"}


class ShareBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


@router.post("/artifacts/editable/{artifact_id}/share")
def share(artifact_id: str, body: ShareBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = owned(db, current_user, artifact_id)
    token = artifact_pages.share(db, row, body.on)
    return {"shared": bool(token), "share_path": f"/p/{token}" if token else None}


@router.get("/public/pages/{token}", response_class=HTMLResponse, include_in_schema=False)
def page(token: str, db: Session = Depends(get_db)):
    row = artifact_pages.resolve(db, token)
    if row is None:
        raise HTTPException(404, "This page isn't shared any more.")
    return HTMLResponse(artifact_pages.render(row, token), headers={
        "Content-Security-Policy": artifact_pages.PAGE_CSP,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    })


# ------------------------------------------------------------------ shared pages as apps (install like any app)
# A shared page runs in a CSP sandbox with an opaque origin, which browsers won't install. So each shared page also
# gets a small trusted shell (/app) with a web app manifest: Chrome and Edge offer Install, and the shell shows the
# page, still sandboxed, filling the window. Saker for desktop opens the same shell in its own window.
SHELL_CSP = ("default-src 'none'; frame-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; "
             "script-src 'unsafe-inline'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def _shared(db: Session, token: str):
    if token.startswith("pv."):  # private previews can't be installed
        raise HTTPException(404, "Share this page first.")
    row = artifact_pages.resolve(db, token)
    if row is None:
        raise HTTPException(404, "This page isn't shared any more.")
    return row


@router.get("/public/pages/{token}/manifest.webmanifest", include_in_schema=False)
def page_manifest(token: str, db: Session = Depends(get_db)):
    row = _shared(db, token)
    name = (row.title or "Saker page").strip()[:60] or "Saker page"
    base = f"/api/v1/public/pages/{token}"
    return JSONResponse({
        "id": f"{base}/app", "name": name, "short_name": name[:12], "start_url": f"{base}/app", "scope": f"{base}/",
        "display": "standalone", "background_color": "#262624", "theme_color": "#262624",
        "description": "Made with Saker",
        "icons": [{"src": "/brand/saker-v3-icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/brand/saker-v3-icon-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "/brand/saker-v3-icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
    }, media_type="application/manifest+json", headers={"Cache-Control": "no-store"})


@router.get("/public/pages/{token}/app", response_class=HTMLResponse, include_in_schema=False)
def page_app(token: str, db: Session = Depends(get_db)):
    row = _shared(db, token)
    title = html.escape((row.title or "Saker page").strip()[:80] or "Saker page")
    safe = html.escape(token, quote=True)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title}</title><meta name="theme-color" content="#262624">
<link rel="manifest" href="/api/v1/public/pages/{safe}/manifest.webmanifest">
<link rel="icon" href="/brand/saker-v3-favicon-32.png"><link rel="apple-touch-icon" href="/brand/saker-v3-apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="{title}">
<style>
html, body {{ margin: 0; height: 100%; background: #262624; }}
iframe {{ position: fixed; inset: 0; width: 100%; height: 100%; border: 0; background: #fff; }}
#install {{ position: fixed; right: 14px; bottom: 14px; z-index: 2; display: none; align-items: center; gap: 8px;
  padding: 9px 14px; border: 0; border-radius: 999px; background: rgba(31,30,29,.94); color: #f4f2ed;
  font: 600 13px system-ui, -apple-system, "Segoe UI", sans-serif; box-shadow: 0 6px 22px rgba(0,0,0,.25); cursor: pointer; }}
#install span {{ font-weight: 400; color: #b9b6ae; }}
@media (display-mode: standalone) {{ #install {{ display: none !important; }} }}
</style></head><body>
<iframe src="/p/{safe}" title="{title}" allow="clipboard-write; fullscreen"></iframe>
<button id="install" type="button">Install app <span>opens in its own window</span></button>
<script>
let ask = null;
const btn = document.getElementById("install");
window.addEventListener("beforeinstallprompt", e => {{ e.preventDefault(); ask = e; btn.style.display = "inline-flex"; }});
btn.addEventListener("click", async () => {{ if (!ask) return; ask.prompt(); await ask.userChoice; ask = null; btn.style.display = "none"; }});
window.addEventListener("appinstalled", () => {{ btn.style.display = "none"; }});
</script></body></html>"""
    return HTMLResponse(page, headers={"Content-Security-Policy": SHELL_CSP, "X-Content-Type-Options": "nosniff",
                                       "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


@router.post("/artifacts/shared/{token}/copy", status_code=201)
def copy_shared(token: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Make your own copy of something someone shared (like remixing on Claude). It's yours to change; theirs stays as it is."""
    from app.services.editable_artifact_service import create, serialize

    row = None if token.startswith("pv.") else artifact_pages.resolve(db, token)
    if row is None:
        raise HTTPException(404, "This page isn't shared any more.")
    title = row.title if row.username == current_user else f"{row.title} (copy)"
    return serialize(create(db, current_user, title=title[:200], kind=row.kind, content=row.content, project_id=None))


# ---------------------------------------------------------------- what pages can do (window.saker)

_OPEN = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _page(db: Session, token: str):
    row = artifact_pages.resolve(db, token)
    if row is None:
        raise page_runtime.PageError(404, "This page isn't available any more.")
    return row


def _reply(fn):
    try:
        return JSONResponse(fn(), headers=_OPEN)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)


async def _body(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > 200_000:
        raise page_runtime.PageError(413, "That's too big.")
    try:
        data = json.loads(raw or b"{}")
    except ValueError as exc:
        raise page_runtime.PageError(422, "Send JSON.") from exc
    if not isinstance(data, dict):
        raise page_runtime.PageError(422, "Send JSON.")
    return data


@router.post("/public/pages/{token}/ai", include_in_schema=False)
async def page_ai(token: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)
    return _reply(lambda: {"text": page_runtime.ask(db, _page(db, token), token, str(body.get("prompt") or ""),
                                                    str(body.get("system") or ""))})


@router.get("/public/pages/{token}/data", include_in_schema=False)
def page_keys(token: str, db: Session = Depends(get_db)):
    return _reply(lambda: {"keys": page_runtime.keys(db, _page(db, token))})


@router.get("/public/pages/{token}/data/{key}", include_in_schema=False)
def page_get(token: str, key: str, db: Session = Depends(get_db)):
    return _reply(lambda: {"value": page_runtime.get(db, _page(db, token), key)})


@router.post("/public/pages/{token}/data/{key}", include_in_schema=False)
async def page_put(token: str, key: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except page_runtime.PageError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=_OPEN)
    value = None if body.get("remove") else str(body.get("value") if body.get("value") is not None else "")
    return _reply(lambda: (page_runtime.put(db, _page(db, token), token, key, value), {"ok": True})[1])

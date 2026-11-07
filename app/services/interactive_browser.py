"""Isolated Playwright runtime for project-owned Falcon Work sessions."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

try:
    from playwright.sync_api import BrowserContext, Page, sync_playwright
except ImportError:  # Keep the API available when the optional browser runtime is absent.
    BrowserContext = Any
    Page = Any
    sync_playwright = None

from app.models import WorkSession
from app.services.artifact_storage import artifact_metadata, user_artifact_root
from app.services.security_service import decrypt_secret, encrypt_secret
from app.services.work_browser import _safe_url

MAX_TEXT = 100_000
MAX_ELEMENTS = 300
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
SCREENSHOT_ROOT = Path("data/work-browser").resolve()
SENSITIVE_PARTS = ("password", "passwd", "secret", "token", "credit-card", "cc-number")
COMMIT_LABELS = ("buy", "pay", "purchase", "book", "send", "submit", "publish", "delete", "confirm", "place order")
TARGET_FIELDS = ("ref", "tag", "role", "name", "type")


def _deadline_ms(deadline_at: datetime | None, ceiling_ms: int) -> int:
    if deadline_at is None:
        return ceiling_ms
    aware = deadline_at if deadline_at.tzinfo else deadline_at.replace(tzinfo=timezone.utc)
    remaining = int((aware - datetime.now(timezone.utc)).total_seconds() * 1000)
    if remaining <= 0:
        raise HTTPException(408, "Work browser Run deadline expired")
    return min(ceiling_ms, max(1, remaining))


def _browser_runtime():
    if sync_playwright is None:
        raise HTTPException(
            503,
            "Interactive browser support is not installed on this Falcon worker.",
        )
    return sync_playwright()


def action_requires_approval(action_type: str, target: str | None) -> bool:
    if action_type == "press" and str(target or "") in {"Enter", "Space"}:
        return True
    if action_type != "click":
        return False
    value = str(target or "").casefold()
    return any(label in value for label in COMMIT_LABELS)


def describe_ref(session: WorkSession, ref: str) -> dict[str, Any]:
    if not ref or not ref.startswith("e"):
        raise HTTPException(422, "A current observed element reference is required")
    destination = _safe_url(session.current_url)
    with _browser_runtime() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=_state(session), viewport={"width": 1440, "height": 900})
            context.route("**/*", _route)
            page = context.new_page()
            page.goto(destination, wait_until="domcontentloaded", timeout=30_000)
            element = next((item for item in _annotate(page) if item["ref"] == ref), None)
            if element is None:
                raise HTTPException(409, "The observed element is no longer present; observe the page again")
            return element
        finally:
            browser.close()


def target_identity(element: dict[str, Any]) -> dict[str, str]:
    """Return the stable, reviewable identity bound to a browser approval."""
    return {field: str(element.get(field) or "") for field in TARGET_FIELDS}


def _assert_expected_target(element: dict[str, Any], expected: dict[str, Any] | None) -> None:
    if expected is None:
        return
    actual = target_identity(element)
    reviewed = {field: str(expected.get(field) or "") for field in TARGET_FIELDS}
    if actual != reviewed:
        raise HTTPException(
            409,
            "The browser control changed after it was reviewed; observe it again and request fresh approval",
        )


def _state(session: WorkSession) -> dict[str, Any] | None:
    payload = _state_payload(session)
    if "storage_state" in payload:
        value = payload.get("storage_state")
        return value if isinstance(value, dict) else None
    return payload or None


def _state_payload(session: WorkSession) -> dict[str, Any]:
    if not session.browser_state_encrypted:
        return {}
    try:
        value = json.loads(decrypt_secret(session.browser_state_encrypted))
    except Exception as exc:
        raise HTTPException(409, "The encrypted browser session could not be restored") from exc
    return value if isinstance(value, dict) else {}


def _field_state(session: WorkSession) -> list[dict[str, Any]]:
    value = _state_payload(session).get("field_state", [])
    return [item for item in value[:100] if isinstance(item, dict)] if isinstance(value, list) else []


def _route(route) -> None:
    url = route.request.url
    if url.startswith(("about:", "data:", "blob:")):
        route.continue_()
        return
    try:
        _safe_url(url)
    except HTTPException:
        route.abort("blockedbyclient")
        return
    route.continue_()


def _annotate(page: Page) -> list[dict[str, Any]]:
    return page.evaluate(
        """(limit) => Array.from(document.querySelectorAll(
          'a,button,input,textarea,select,[role="button"],[role="link"],[contenteditable="true"]'
        )).slice(0, limit).map((el, index) => {
          const ref = `e${index}`; el.setAttribute('data-falcon-ref', ref);
          const rect = el.getBoundingClientRect();
          return {ref, tag: el.tagName.toLowerCase(), role: el.getAttribute('role') || '',
            name: (el.getAttribute('aria-label') || el.innerText || el.getAttribute('name') || el.getAttribute('placeholder') || '').trim().slice(0,300),
            type: el.getAttribute('type') || '', disabled: !!el.disabled,
            visible: rect.width > 0 && rect.height > 0};
        })""",
        MAX_ELEMENTS,
    )


def _session_folder(session: WorkSession) -> Path:
    owner = hashlib.sha256(session.username.encode()).hexdigest()[:20]
    folder = (SCREENSHOT_ROOT / owner / session.id).resolve()
    if SCREENSHOT_ROOT != folder and SCREENSHOT_ROOT not in folder.parents:
        raise HTTPException(500, "Invalid browser screenshot boundary")
    return folder


def screenshot_file(session: WorkSession) -> Path:
    if not session.screenshot_path:
        raise HTTPException(404, "Browser screenshot not found")
    expected = (_session_folder(session) / "latest.png").resolve()
    if Path(session.screenshot_path).resolve() != expected or not expected.is_file():
        raise HTTPException(404, "Browser screenshot not found")
    return expected


def delete_session_data(session: WorkSession) -> None:
    folder = _session_folder(session)
    if folder.exists():
        shutil.rmtree(folder)


def _snapshot(page: Page, session: WorkSession, deadline_at: datetime | None = None) -> dict[str, Any]:
    _deadline_ms(deadline_at, 30_000)
    elements = _annotate(page)
    try:
        accessibility = page.locator("body").aria_snapshot(timeout=_deadline_ms(deadline_at, 5_000))[:50_000]
    except Exception:
        accessibility = ""
    text = page.locator("body").inner_text(timeout=_deadline_ms(deadline_at, 10_000))[:MAX_TEXT]
    folder = _session_folder(session)
    folder.mkdir(parents=True, exist_ok=True)
    screenshot = folder / "latest.png"
    page.screenshot(path=str(screenshot), full_page=False, timeout=_deadline_ms(deadline_at, 10_000))
    return {
        "url": page.url,
        "title": page.title()[:500],
        "text": text,
        "accessibility": accessibility,
        "elements": elements,
        "screenshot_available": True,
    }


def _restore_fields(page: Page, elements: list[dict[str, Any]], fields: list[dict[str, Any]]) -> None:
    for item in fields:
        ref = str(item.get("ref") or "")
        expected = item.get("target")
        element = next((candidate for candidate in elements if candidate["ref"] == ref), None)
        if element is None:
            raise HTTPException(409, "A previously entered browser field changed; observe and enter it again")
        _assert_expected_target(element, expected if isinstance(expected, dict) else None)
        locator = page.locator(f'[data-falcon-ref="{ref}"]').first
        value = str(item.get("value") or "")
        if item.get("action") == "upload":
            try:
                content = base64.b64decode(value, validate=True)
            except Exception as exc:
                raise HTTPException(409, "A persisted browser upload could not be restored") from exc
            locator.set_input_files(files=[{
                "name": str(item.get("filename") or "upload.txt")[:240],
                "mimeType": str(item.get("mime_type") or "application/octet-stream")[:200],
                "buffer": content,
            }])
        else:
            locator.select_option(value) if item.get("action") == "select" else locator.fill(value)


def _persist(
    context: BrowserContext, page: Page, session: WorkSession,
    field_state: list[dict[str, Any]] | None = None,
    deadline_at: datetime | None = None,
) -> dict[str, Any]:
    snapshot = _snapshot(page, session, deadline_at)
    _deadline_ms(deadline_at, 30_000)
    session.current_url = _safe_url(snapshot["url"])
    session.title = snapshot["title"]
    session.text_excerpt = snapshot["text"][:20_000]
    session.page_json = snapshot
    state = context.storage_state()
    session.browser_state_encrypted = encrypt_secret(json.dumps({
        "storage_state": state, "field_state": list(field_state or [])[:100],
    }, separators=(",", ":")))
    session.screenshot_path = str((_session_folder(session) / "latest.png").resolve())
    return snapshot


def execute(
    session: WorkSession,
    action_type: str,
    *,
    url: str | None = None,
    ref: str | None = None,
    value: str | None = None,
    key: str | None = None,
    expected_target: dict[str, Any] | None = None,
    expected_url: str | None = None,
    expected_context_digest: str | None = None,
    upload_name: str | None = None,
    upload_content: bytes | None = None,
    upload_mime_type: str | None = None,
    deadline_at: datetime | None = None,
) -> dict[str, Any]:
    destination = _safe_url(url or session.current_url)
    reviewed_destination = _safe_url(expected_url) if expected_url is not None else None
    if reviewed_destination is not None and destination != reviewed_destination:
        raise HTTPException(409, "The browser destination changed after review; request fresh approval")
    if expected_context_digest is not None:
        actual_digest = hashlib.sha256((session.browser_state_encrypted or "").encode("utf-8")).hexdigest()
        if actual_digest != expected_context_digest:
            raise HTTPException(409, "The browser form or authentication context changed after review")
    # Capture one decrypted payload: fields and cookies must come from the same reviewed state.
    payload = _state_payload(session)
    stored_fields = payload.get("field_state", [])
    field_state = [item for item in stored_fields[:100] if isinstance(item, dict)] if isinstance(stored_fields, list) else []
    storage_state = payload.get("storage_state") if "storage_state" in payload else (payload or None)
    if storage_state is not None and not isinstance(storage_state, dict):
        raise HTTPException(409, "The encrypted browser authentication state is invalid")
    if action_type == "navigate" and destination != _safe_url(session.current_url):
        field_state = []
    with _browser_runtime() as runtime:
        browser = runtime.chromium.launch(headless=True, timeout=_deadline_ms(deadline_at, 30_000))
        try:
            context = browser.new_context(
                storage_state=storage_state, viewport={"width": 1440, "height": 900}, accept_downloads=True,
            )
            context.route("**/*", _route)
            page = context.new_page()
            page.set_default_timeout(_deadline_ms(deadline_at, 30_000))
            page.set_default_navigation_timeout(_deadline_ms(deadline_at, 30_000))
            downloads: list[dict[str, Any]] = []

            def capture_download(download) -> None:
                suggested = Path(str(download.suggested_filename or "download.bin")).name
                safe = re.sub(r"[^A-Za-z0-9._-]+", "-", suggested).strip(".-")[:160] or "download.bin"
                target = user_artifact_root(session.username) / f"{uuid4().hex[:12]}-{safe}"
                download.save_as(str(target))
                if target.stat().st_size > MAX_DOWNLOAD_BYTES:
                    target.unlink(missing_ok=True)
                    raise HTTPException(413, "Browser download exceeds the 25 MiB limit")
                downloads.append(artifact_metadata(target))

            page.on("download", capture_download)
            page.goto(destination, wait_until="domcontentloaded", timeout=_deadline_ms(deadline_at, 30_000))
            if reviewed_destination is not None and _safe_url(page.url) != reviewed_destination:
                raise HTTPException(409, "The browser redirected to an unreviewed destination; request fresh approval")
            elements = _annotate(page)
            _restore_fields(page, elements, field_state)
            if action_type == "navigate" or action_type == "observe":
                pass
            elif action_type == "click":
                if not ref or not ref.startswith("e"):
                    raise HTTPException(422, "A current observed element reference is required")
                element = next((item for item in elements if item["ref"] == ref), None)
                if element is None:
                    raise HTTPException(409, "The observed element is no longer present; observe the page again")
                _assert_expected_target(element, expected_target)
                page.locator(f'[data-falcon-ref="{ref}"]').first.click(timeout=_deadline_ms(deadline_at, 15_000))
                page.wait_for_load_state("domcontentloaded", timeout=_deadline_ms(deadline_at, 15_000))
                field_state = []
            elif action_type in {"type", "select"}:
                if not ref or value is None or len(value) > 10_000:
                    raise HTTPException(422, "A current element reference and bounded value are required")
                locator = page.locator(f'[data-falcon-ref="{ref}"]').first
                metadata = locator.evaluate(
                    "el => [el.type || '', el.name || '', el.autocomplete || ''].join(' ')"
                ).casefold()
                if any(part in metadata for part in SENSITIVE_PARTS):
                    raise HTTPException(422, "Credential and payment fields require a secure secret/payment handoff")
                locator.select_option(value) if action_type == "select" else locator.fill(value)
                current = target_identity(next(item for item in elements if item["ref"] == ref))
                field_state = [item for item in field_state if item.get("ref") != ref]
                field_state.append({"ref": ref, "target": current, "action": action_type, "value": value})
            elif action_type == "upload":
                if not ref or upload_content is None or not upload_name:
                    raise HTTPException(422, "A current file input and project file are required")
                if len(upload_content) > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Browser uploads are limited to 5 MiB")
                element = next((item for item in elements if item["ref"] == ref), None)
                if element is None or element.get("tag") != "input" or element.get("type") != "file":
                    raise HTTPException(422, "The selected browser control is not a file input")
                locator = page.locator(f'[data-falcon-ref="{ref}"]').first
                mime_type = upload_mime_type or mimetypes.guess_type(upload_name)[0] or "application/octet-stream"
                locator.set_input_files(files=[{
                    "name": Path(upload_name).name[:240], "mimeType": mime_type[:200], "buffer": upload_content,
                }])
                encoded = base64.b64encode(upload_content).decode()
                field_state = [item for item in field_state if item.get("ref") != ref]
                field_state.append({
                    "ref": ref, "target": target_identity(element), "action": "upload",
                    "filename": Path(upload_name).name[:240], "mime_type": mime_type[:200], "value": encoded,
                })
            elif action_type == "scroll":
                amount = max(-5000, min(5000, int(value or "700")))
                page.mouse.wheel(0, amount)
            elif action_type == "press":
                if key not in {"Enter", "Escape", "Tab", "ArrowDown", "ArrowUp", "Space"}:
                    raise HTTPException(422, "Unsupported browser key")
                page.keyboard.press(key)
                page.wait_for_timeout(_deadline_ms(deadline_at, 300))
                if key in {"Enter", "Space"}:
                    field_state = []
            else:
                raise HTTPException(422, "Unsupported interactive browser action")
            page.wait_for_timeout(_deadline_ms(deadline_at, 300))
            snapshot = _persist(context, page, session, field_state, deadline_at)
            if downloads:
                snapshot["downloads"] = downloads
                session.page_json = snapshot
            return snapshot
        finally:
            browser.close()

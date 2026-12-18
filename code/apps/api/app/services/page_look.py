"""Look at a web page in a real browser on the Saker Code server: screenshot, text, console errors, failed requests.

Used for public pages and for the app running on a project's cloud computer (reached at its public preview address).
Every request the page makes must go to a public address, so pages can't reach the server's private network.
Playwright's sync API can't run inside the agent's event loop, so each look runs on its own thread.
"""
from __future__ import annotations

import base64
import concurrent.futures
import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

_pool = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="saker-look")


class LookError(Exception):
    pass


def available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        return False
    return True


def _public(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


WAIT_FOR_SECONDS = 15


def _render(url: str, mobile: bool, full_page: bool, check, headers: dict[str, str] | None = None,
            wait_for: str | None = None) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    out: dict[str, Any] = {"console": [], "failed": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            ctx = browser.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 800},
                                      device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile)
            target_host = urlparse(url).hostname

            def route(r):
                u = r.request.url
                if u.startswith(("data:", "blob:", "about:")):
                    return r.continue_()
                if check(u):
                    if headers and urlparse(u).hostname == target_host:
                        # Only the app's own host gets the access headers (e.g. the cloud computer's preview token).
                        return r.continue_(headers={**r.request.headers, **headers})
                    return r.continue_()
                return r.abort("blockedbyclient")

            ctx.route("**/*", route)
            page = ctx.new_page()
            page.on("console", lambda m: m.type in ("error", "warning") and out["console"].append(f"{m.type}: {m.text}"[:300]))
            page.on("pageerror", lambda e: out["console"].append(f"uncaught: {e}"[:300]))
            page.on("requestfailed", lambda r: out["failed"].append(f"{r.method} {r.url[:160]} ({r.failure})"[:240]))
            page.on("response", lambda r: r.status >= 400 and out["failed"].append(f"{r.status} {r.url[:160]}"))
            resp = page.goto(url, wait_until="load", timeout=30_000)
            out["status"] = resp.status if resp else None
            try:
                page.wait_for_load_state("networkidle", timeout=5_000)
            except Exception:  # noqa: BLE001 - busy pages never go idle
                pass
            if wait_for:
                # Pages that fetch their data after loading show it later: wait for the text the agent expects.
                try:
                    page.get_by_text(wait_for).first.wait_for(state="visible", timeout=WAIT_FOR_SECONDS * 1000)
                    out["waited_for"] = {"text": wait_for, "found": True}
                except Exception:  # noqa: BLE001 - not found in time; still report what the page shows
                    out["waited_for"] = {"text": wait_for, "found": False, "seconds": WAIT_FOR_SECONDS}
            page.wait_for_timeout(400)
            out["title"] = page.title()
            out["final_url"] = page.url
            out["text"] = page.locator("body").inner_text(timeout=5_000)[:4_000]
            shot = page.screenshot(type="jpeg", quality=70, full_page=full_page)
            out["image"] = {"media_type": "image/jpeg", "data": base64.b64encode(shot).decode()}
        except Exception as exc:  # noqa: BLE001
            out["error"] = str(exc).splitlines()[0][:300]
        finally:
            browser.close()
    out["console"], out["failed"] = out["console"][:30], out["failed"][:30]
    return out


def look(url: str, *, mobile: bool = False, full_page: bool = False, check=None,
         headers: dict[str, str] | None = None, wait_for: str | None = None) -> dict[str, Any]:
    """Render ``url``. ``check(url) -> bool`` decides which requests may go out (default: public addresses only)."""
    check = check or _public
    if not check(url):
        raise LookError("Only public web addresses can be opened.")
    try:
        return _pool.submit(_render, url, mobile, full_page, check, headers, wait_for or None).result(timeout=75)
    except concurrent.futures.TimeoutError as exc:
        raise LookError("The page took too long to open.") from exc

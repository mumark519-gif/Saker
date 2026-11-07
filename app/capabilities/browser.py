from __future__ import annotations

from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


class BrowserCapability:
    """Read public web pages with a deterministic HTTP fallback.

    This is intentionally a reader, not an unrestricted desktop browser.
    Interactive browser automation remains behind the Playwright/tool layer.
    """

    def open(self, url: str, *, timeout: int = 30, max_chars: int = 200_000) -> dict:
        url = str(url or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return {"success": False, "error": "Only absolute HTTP(S) URLs are supported."}

        try:
            response = requests.get(
                url,
                timeout=max(1, min(int(timeout), 120)),
                allow_redirects=True,
                headers={"User-Agent": "FalconAI/1.0 (+https://falcon.ai)"},
            )
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            text = response.text
            if "html" in content_type.lower():
                soup = BeautifulSoup(text, "html.parser")
                for node in soup(["script", "style", "noscript", "svg"]):
                    node.decompose()
                text = soup.get_text(separator="\n", strip=True)

            return {
                "success": True,
                "url": response.url,
                "status_code": response.status_code,
                "content_type": content_type,
                "text": text[:max_chars],
                "truncated": len(text) > max_chars,
            }
        except Exception as exc:
            return {"success": False, "url": url, "error": f"Browser request failed: {exc}"}

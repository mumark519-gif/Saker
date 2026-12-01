"""Trusted read-only HTTP search child; no database or Work execution loop."""
from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
RESULT_PREFIX = "FALCON_WORK_SEARCH_RESULT:"


def main() -> int:
    try:
        request = json.load(sys.stdin)
        from app.tools.web_search import web_search
        with open(os.devnull, "w", encoding="utf-8") as discarded, contextlib.redirect_stdout(discarded):
            response = web_search(request["query"], timeout_seconds=request["timeout_seconds"])
        if isinstance(response, dict) and response.get("success") is False:
            response = {"success": False, "error": "Search provider unavailable.", "output": []}
        result = {"ok": True, "response": response}
        encoded = json.dumps(result, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 2 * 1024 * 1024:
            raise ValueError("Search response exceeds evidence limits")
        code = 0
    except Exception:
        encoded = json.dumps({"ok": False})
        code = 1
    sys.stdout.write(RESULT_PREFIX + encoded + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

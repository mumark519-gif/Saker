"""One read-only search invocation bounded by a disposable process."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

from app.core.settings import settings

CHILD_PATH = Path(__file__).with_name("work_search_child.py")
RESULT_PREFIX = "FALCON_WORK_SEARCH_RESULT:"
_ENV_KEYS = {"PATH", "SystemRoot", "WINDIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
             "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "TAVILY_API_KEY"}


def search_environment() -> dict[str, str]:
    return {**{key: value for key, value in os.environ.items() if key in _ENV_KEYS},
            "PYTHONIOENCODING": "utf-8", "PYTHON_DOTENV_DISABLED": "1"}


def search_in_subprocess(query: str, timeout_seconds: float, *, child_path: Path = CHILD_PATH) -> dict | list:
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("Search invocation requires a finite positive deadline.")
    if not child_path.is_file():
        raise RuntimeError("Work search process is unavailable.")
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(child_path.resolve())],
            input=json.dumps({"query": query, "timeout_seconds": timeout_seconds}),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=search_environment(), timeout=timeout_seconds, check=False,
        )
    except subprocess.TimeoutExpired:
        # subprocess.run kills and waits for the direct child before raising.
        raise RuntimeError("Work search exceeded its invocation deadline.") from None
    line = next((line[len(RESULT_PREFIX):] for line in reversed((completed.stdout or "").splitlines())
                 if line.startswith(RESULT_PREFIX)), None)
    try:
        result = json.loads(line) if line else None
    except json.JSONDecodeError:
        result = None
    if completed.returncode != 0 or not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError("Work search process failed. Check the search provider and retry.")
    response = result.get("response")
    if not isinstance(response, (dict, list)):
        raise RuntimeError("Work search process returned invalid evidence.")
    return response


def search_work_web(query: str, *, timeout_seconds: float):
    if settings.env == "testing":
        from app.tools.web_search import web_search
        return web_search(query, timeout_seconds=timeout_seconds)
    return search_in_subprocess(query, timeout_seconds)

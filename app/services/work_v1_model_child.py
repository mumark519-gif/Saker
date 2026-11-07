"""Trusted, disposable process for one bounded Falcon Work model invocation."""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

RESULT_PREFIX = "FALCON_WORK_MODEL_RESULT:"


def main() -> int:
    try:
        request = json.load(sys.stdin)
        with open(os.devnull, "w", encoding="utf-8") as discarded, contextlib.redirect_stdout(discarded):
            from app.intelligence.model_router import model_router

            answer, route = model_router.generate_with_meta(
                request["task"], request["prompt"], domain=request.get("domain", "coding"),
                complexity=request.get("complexity", "complex"),
                profile=request.get("profile", "falcon-code"), max_tokens=request["max_tokens"],
                provider=request["provider"], model=request["model"], allow_fallback=False,
                timeout_seconds=request["timeout_seconds"],
            )
        if route.provider != request["provider"] or route.model != request["model"]:
            raise RuntimeError("The budgeted model route changed during invocation.")
        result = {"ok": True, "answer": answer, "provider": route.provider, "model": route.model}
        code = 0
    except Exception as exc:
        # Provider messages may contain request details. Return the type only.
        result = {"ok": False, "error_type": type(exc).__name__}
        code = 1
    sys.stdout.write(RESULT_PREFIX + json.dumps(result, ensure_ascii=False) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

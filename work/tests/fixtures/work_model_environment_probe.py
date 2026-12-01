"""Offline child-process probe; never return credential values to the parent."""

import json
import os
import sys

request = json.load(sys.stdin)
assert request["provider"] == "gemini"
assert os.environ.get("GOOGLE_API_KEY") == "synthetic-gemini-process-key"
assert os.environ.get("GEMINI_MODEL") == "synthetic-gemini-model"
assert os.environ.get("PYTHON_DOTENV_DISABLED") == "1"
assert os.environ.get("AI_PROVIDER") == "gemini"
assert request["domain"] == "research"
assert request["complexity"] == {"mode-fast": "simple", "mode-reasoning": "complex"}.get(request["task"])
assert request["profile"] is None
assert request["max_tokens"] == 64
assert {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DATABASE_URL", "SECRET_KEY", "AWS_SECRET_ACCESS_KEY"}.isdisjoint(
    os.environ
)
result = {
    "ok": True, "answer": "Scoped process verified.",
    "provider": request["provider"], "model": request["model"],
}
if request["task"] == "spoof-provider":
    result["provider"] = "openai"
elif request["task"] == "spoof-model":
    result["model"] = "unbudgeted-model"
sys.stdout.write("FALCON_WORK_MODEL_RESULT:" + json.dumps(result) + "\n")

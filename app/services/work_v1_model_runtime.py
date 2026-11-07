"""Hard wall-clock boundary around one Falcon Work model call."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from app.core.settings import settings
from app.intelligence.model_router import model_router

RESULT_PREFIX = "FALCON_WORK_MODEL_RESULT:"
CHILD_PATH = Path(__file__).with_name("work_v1_model_child.py")
_PROVIDER_ENV = {
    "openai": ("OPENAI_API_KEY", "OPENAI_MODEL"),
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"),
    "gemini": ("GOOGLE_API_KEY", "GEMINI_MODEL"),
    "kimi": ("KIMI_API_KEY", "KIMI_MODEL"),
    "xai": ("XAI_API_KEY", "XAI_MODEL"),
    "openai-compatible": (
        "OPENAI_COMPATIBLE_API_KEY", "OPENAI_COMPATIBLE_BASE_URL", "OPENAI_COMPATIBLE_MODEL",
    ),
    "falcon": (
        "FALCON_MODEL_ID", "FALCON_MODEL_BACKEND", "FALCON_INFERENCE_URL",
        "FALCON_INFERENCE_KEY", "FALCON_INFERENCE_MODEL", "FALCON_OLLAMA_HOST",
        "FALCON_OLLAMA_MODEL", "FALCON_HF_MODEL", "FALCON_ENABLE_CACHE",
    ),
}
_RUNTIME_ENV = (
    "PATH", "SystemRoot", "WINDIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
    "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "HF_HOME", "HUGGINGFACE_HUB_CACHE",
    "TRANSFORMERS_CACHE", "TORCH_HOME",
)


@dataclass(frozen=True)
class ModelRoute:
    provider: str
    model: str


def _model_environment(provider: str) -> dict[str, str]:
    if provider not in _PROVIDER_ENV:
        raise RuntimeError("The selected model provider is not permitted in the Work process.")
    allowed = set(_RUNTIME_ENV) | set(_PROVIDER_ENV[provider])
    environment = {key: value for key, value in os.environ.items() if key in allowed}
    environment.update({
        "PYTHONIOENCODING": "utf-8", "PYTHON_DOTENV_DISABLED": "1",
        "APP_ENV": settings.env, "AI_PROVIDER": provider,
    })
    return environment


def _generate_in_subprocess(task: str, prompt: str, provider: str, model: str,
                            max_tokens: int, timeout_seconds: float,
                            *, child_path: Path = CHILD_PATH, domain: str | None = "coding",
                            complexity: str | None = "complex",
                            profile: str | None = "falcon-code") -> tuple[str, ModelRoute]:
    if not child_path.is_file():
        raise RuntimeError("Falcon Work model process is unavailable.")
    request = json.dumps({
        "task": task, "prompt": prompt, "provider": provider, "model": model,
        "max_tokens": max_tokens, "timeout_seconds": timeout_seconds,
        "domain": domain, "complexity": complexity, "profile": profile,
    }, ensure_ascii=False)
    environment = _model_environment(provider)
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(child_path.resolve())],
            input=request, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=environment,
            timeout=timeout_seconds, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Coding model exceeded its invocation deadline.") from exc
    line = next((item[len(RESULT_PREFIX):] for item in reversed((completed.stdout or "").splitlines())
                 if item.startswith(RESULT_PREFIX)), None)
    try:
        payload = json.loads(line) if line is not None else None
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict) or not payload.get("ok") or completed.returncode != 0:
        error_type = payload.get("error_type", "UnknownError") if isinstance(payload, dict) else "UnknownError"
        raise RuntimeError(f"Coding model process failed ({str(error_type)[:80]}).")
    if payload.get("provider") != provider or payload.get("model") != model:
        raise RuntimeError("Coding model returned an unbudgeted route.")
    return str(payload.get("answer") or ""), ModelRoute(provider, model)


def generate_coding_proposal(task: str, prompt: str, provider: str, model: str,
                             max_tokens: int, timeout_seconds: float) -> tuple[str, ModelRoute]:
    if settings.env == "testing":
        return model_router.generate_with_meta(
            task, prompt, domain="coding", complexity="complex", profile="falcon-code",
            max_tokens=max_tokens, provider=provider, model=model, allow_fallback=False,
            timeout_seconds=timeout_seconds,
        )
    return _generate_in_subprocess(task, prompt, provider, model, max_tokens, timeout_seconds)


def generate_work_model(task: str, prompt: str, provider: str, model: str,
                        max_tokens: int, timeout_seconds: float, *,
                        domain: str | None = None, profile: str | None = None,
                        complexity: str | None = None) -> tuple[str, ModelRoute]:
    """One budgeted Work call with a process-level wall-clock deadline outside tests."""
    if settings.env == "testing":
        return model_router.generate_with_meta(
            task, prompt, domain=domain, profile=profile, max_tokens=max_tokens,
            **({"complexity": complexity} if complexity is not None else {}),
            provider=provider, model=model, allow_fallback=False,
            timeout_seconds=timeout_seconds,
        )
    return _generate_in_subprocess(
        task, prompt, provider, model, max_tokens, timeout_seconds,
        domain=domain, complexity=complexity, profile=profile,
    )

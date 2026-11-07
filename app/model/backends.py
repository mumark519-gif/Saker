from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any
from urllib.request import Request, urlopen

from app.core.settings import settings


def _http_json(url: str, payload: dict[str, Any] | None = None, *, timeout: float = 8.0) -> Any:
    data = None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
        return json.loads(body) if body else {}


class OllamaBackend:
    name = "ollama"

    def available(self) -> bool:
        if settings.env == "testing":
            return False
        try:
            result = _http_json(f"{settings.falcon_ollama_host.rstrip('/')}/api/tags", timeout=0.25)
            if not isinstance(result, dict) or not isinstance(result.get("models"), list):
                return False
            chosen = settings.falcon_ollama_model.strip()
            if not chosen:
                return False

            def normalized(name: str) -> str:
                return name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"

            return any(
                isinstance(item, dict)
                and any(
                    isinstance(item.get(field), str)
                    and normalized(item[field]) == normalized(chosen)
                    for field in ("name", "model")
                )
                for item in result["models"]
            )
        except Exception:
            return False

    def generate(self, prompt: str, model: str | None = None) -> str:
        payload = {
            "model": model or settings.falcon_ollama_model,
            "prompt": prompt,
            "stream": False,
        }
        result = _http_json(f"{settings.falcon_ollama_host.rstrip('/')}/api/generate", payload, timeout=settings.ai_timeout)
        return str(result.get("response") or "")

    def stream(self, prompt: str, model: str | None = None) -> Iterator[str]:
        payload = {
            "model": model or settings.falcon_ollama_model,
            "prompt": prompt,
            "stream": True,
        }
        data = json.dumps(payload).encode("utf-8")
        request = Request(
            f"{settings.falcon_ollama_host.rstrip('/')}/api/generate",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=settings.ai_timeout) as response:
            for raw in response:
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                chunk = event.get("response")
                if chunk:
                    yield str(chunk)


class OpenAICompatBackend:
    name = "openai_compat"

    def available(self) -> bool:
        return bool(settings.falcon_inference_url and settings.falcon_inference_model)

    def generate(self, prompt: str, model: str | None = None) -> str:
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.falcon_inference_key or "falcon",
            base_url=settings.falcon_inference_url,
            timeout=settings.ai_timeout,
            max_retries=0,
        )
        chosen = model or settings.falcon_inference_model
        response = client.chat.completions.create(
            model=chosen,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content or ""

    def stream(self, prompt: str, model: str | None = None) -> Iterator[str]:
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.falcon_inference_key or "falcon",
            base_url=settings.falcon_inference_url,
            timeout=settings.ai_timeout,
            max_retries=0,
        )
        chosen = model or settings.falcon_inference_model
        stream = client.chat.completions.create(
            model=chosen,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta


class HuggingFaceBackend:
    name = "huggingface"

    def available(self) -> bool:
        if not settings.falcon_hf_model:
            return False
        try:
            import transformers  # noqa: F401
        except Exception:
            return False
        return True

    def generate(self, prompt: str, model: str | None = None) -> str:
        from transformers import pipeline

        pipe = pipeline("text-generation", model=model or settings.falcon_hf_model)
        result = pipe(prompt, max_new_tokens=256, do_sample=False)
        text = result[0]["generated_text"]
        if text.startswith(prompt):
            return text[len(prompt) :].strip()
        return str(text)

    def stream(self, prompt: str, model: str | None = None) -> Iterator[str]:
        yield self.generate(prompt, model=model)

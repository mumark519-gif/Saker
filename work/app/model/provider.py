from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.core.contracts import ProviderResponse
from app.core.settings import settings
from app.model.runtime import runtime
from app.services.ai.providers import BaseProvider, ProviderError


class FalconProvider(BaseProvider):
    """Saker's first-party model provider.

    Outside production the deterministic Core logic keeps development and tests
    offline. In production this provider is available only when a real model
    server is connected, so the router moves on to Anthropic, OpenAI and others.
    """

    name = "falcon"

    def __init__(self) -> None:
        self.model = settings.falcon_model_id

    def available(self) -> bool:
        if settings.env == "production":
            return runtime.real_backend_available()
        return True

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        try:
            model = str(kwargs.get("model") or self.model)
            text, backend = runtime.generate(prompt, model=model)
            return ProviderResponse(self.name, model, text, {"backend": backend})
        except Exception as exc:
            raise ProviderError(f"Saker model failed: {exc}", provider=self.name) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        try:
            model = str(kwargs.get("model") or self.model)
            yield from runtime.stream(prompt, model=model)
        except Exception as exc:
            raise ProviderError(f"Saker model streaming failed: {exc}", provider=self.name) from exc

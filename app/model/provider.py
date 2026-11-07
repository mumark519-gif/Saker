from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.core.contracts import ProviderResponse
from app.core.settings import settings
from app.model.runtime import runtime
from app.services.ai.providers import BaseProvider, ProviderError


class FalconProvider(BaseProvider):
    """Falcon's first-party model provider. Core is always available."""

    name = "falcon"

    def __init__(self) -> None:
        self.model = settings.falcon_model_id

    def available(self) -> bool:
        return True

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        try:
            model = str(kwargs.get("model") or self.model)
            text, backend = runtime.generate(prompt, model=model)
            return ProviderResponse(self.name, model, text, {"backend": backend})
        except Exception as exc:
            raise ProviderError(f"Falcon model failed: {exc}", provider=self.name) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        try:
            model = str(kwargs.get("model") or self.model)
            yield from runtime.stream(prompt, model=model)
        except Exception as exc:
            raise ProviderError(f"Falcon model streaming failed: {exc}", provider=self.name) from exc

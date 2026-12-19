from __future__ import annotations

import time
from typing import Any, Iterator

from app.core.contracts import ProviderResponse
from app.core.settings import settings


class ProviderError(RuntimeError):
    """Normalized error raised when a model provider cannot serve a request."""

    def __init__(self, message: str, *, provider: str | None = None, retryable: bool = True) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class BaseProvider:
    name = "base"

    def available(self) -> bool:
        return False

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        raise NotImplementedError

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        yield self.generate(prompt, **kwargs).text

    @staticmethod
    def _is_quota_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return any(token in text for token in ("insufficient_quota", "credit_balance_exhausted", "quota"))

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return any(
            token in text
            for token in ("429", "rate limit", "too many requests", "rate_limit")
        )


class OpenAIProvider(BaseProvider):
    name = "openai"

    def __init__(self) -> None:
        self.key = settings.openai_api_key
        self.model = settings.openai_model

    def available(self) -> bool:
        return bool(self.key)

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        if not self.key:
            raise ProviderError("OPENAI_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            from openai import OpenAI

            model = kwargs.get("model", self.model)
            client = OpenAI(api_key=self.key, timeout=kwargs.get("timeout_seconds", settings.ai_timeout), max_retries=0)
            response = client.responses.create(model=model, input=prompt,
                                               max_output_tokens=kwargs.get("max_tokens", 4096))
            return ProviderResponse(self.name, model, getattr(response, "output_text", "") or "", response)
        except Exception as exc:
            if self._is_rate_limit_error(exc):
                raise ProviderError(
                    "OpenAI rate limit reached; try again shortly",
                    provider=self.name,
                    retryable=True,
                ) from exc
            raise ProviderError(
                f"OpenAI request failed: {exc}",
                provider=self.name,
                retryable=not self._is_quota_error(exc),
            ) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        if not self.key:
            raise ProviderError("OPENAI_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            from openai import OpenAI

            model = kwargs.get("model", self.model)
            client = OpenAI(api_key=self.key, timeout=settings.ai_timeout, max_retries=0)
            with client.responses.stream(model=model, input=prompt) as stream:
                for event in stream:
                    if getattr(event, "type", "") == "response.output_text.delta":
                        delta = getattr(event, "delta", "")
                        if delta:
                            yield delta
        except Exception as exc:
            if self._is_rate_limit_error(exc):
                raise ProviderError(
                    "OpenAI rate limit reached; try again shortly",
                    provider=self.name,
                    retryable=True,
                ) from exc
            raise ProviderError(
                f"OpenAI streaming request failed: {exc}",
                provider=self.name,
                retryable=not self._is_quota_error(exc),
            ) from exc


class OpenAICompatibleProvider(BaseProvider):
    name = "openai-compatible"

    def __init__(self) -> None:
        self.key = settings.openai_compatible_api_key
        self.base = settings.openai_compatible_base_url
        self.model = settings.openai_compatible_model

    def available(self) -> bool:
        return bool(self.key and self.base and self.model)

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        if not self.available():
            raise ProviderError("OpenAI-compatible provider is not configured", provider=self.name, retryable=False)
        try:
            from openai import OpenAI

            model = kwargs.get("model", self.model)
            client = OpenAI(api_key=self.key, base_url=self.base,
                            timeout=kwargs.get("timeout_seconds", settings.ai_timeout), max_retries=0)
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": prompt}],
                max_tokens=kwargs.get("max_tokens", 4096),
            )
            text = response.choices[0].message.content or ""
            return ProviderResponse(self.name, model, text, response)
        except Exception as exc:
            raise ProviderError(f"OpenAI-compatible request failed: {exc}", provider=self.name) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        if not self.available():
            raise ProviderError("OpenAI-compatible provider is not configured", provider=self.name, retryable=False)
        try:
            from openai import OpenAI

            model = kwargs.get("model", self.model)
            client = OpenAI(api_key=self.key, base_url=self.base, timeout=settings.ai_timeout, max_retries=0)
            stream = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as exc:
            raise ProviderError(f"OpenAI-compatible streaming request failed: {exc}", provider=self.name) from exc


class GeminiProvider(BaseProvider):
    name = "gemini"

    def __init__(self) -> None:
        self.key = settings.google_api_key
        self.model = settings.gemini_model

    def available(self) -> bool:
        return bool(self.key)

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        if not self.available():
            raise ProviderError("GOOGLE_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            from google import genai

            model = kwargs.get("model", self.model)
            client = genai.Client(api_key=self.key)
            response = client.models.generate_content(model=model, contents=prompt)
            return ProviderResponse(self.name, model, getattr(response, "text", "") or "", response)
        except Exception as exc:
            raise ProviderError(f"Gemini request failed: {exc}", provider=self.name) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        if not self.available():
            raise ProviderError("GOOGLE_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            from google import genai

            model = kwargs.get("model", self.model)
            client = genai.Client(api_key=self.key)
            for chunk in client.models.generate_content_stream(model=model, contents=prompt):
                text = getattr(chunk, "text", None)
                if text:
                    yield text
        except Exception as exc:
            raise ProviderError(f"Gemini streaming request failed: {exc}", provider=self.name) from exc


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(self) -> None:
        self.key = settings.anthropic_api_key
        self.model = settings.anthropic_model

    def available(self) -> bool:
        return bool(self.key)

    def generate(self, prompt: str, **kwargs: Any) -> ProviderResponse:
        if not self.key:
            raise ProviderError("ANTHROPIC_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            import anthropic

            model = kwargs.get("model", self.model)
            client = anthropic.Anthropic(api_key=self.key,
                                         timeout=kwargs.get("timeout_seconds", settings.ai_timeout), max_retries=0)
            response = client.messages.create(
                model=model,
                max_tokens=kwargs.get("max_tokens", 4096),
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(getattr(item, "text", "") for item in getattr(response, "content", []))
            return ProviderResponse(self.name, model, text, response)
        except Exception as exc:
            raise ProviderError(f"Anthropic request failed: {exc}", provider=self.name) from exc

    def stream(self, prompt: str, **kwargs: Any) -> Iterator[str]:
        if not self.key:
            raise ProviderError("ANTHROPIC_API_KEY is not configured", provider=self.name, retryable=False)
        try:
            import anthropic

            model = kwargs.get("model", self.model)
            client = anthropic.Anthropic(api_key=self.key, timeout=settings.ai_timeout, max_retries=0)
            with client.messages.stream(
                model=model,
                max_tokens=kwargs.get("max_tokens", 4096),
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                yield from stream.text_stream
        except Exception as exc:
            raise ProviderError(f"Anthropic streaming request failed: {exc}", provider=self.name) from exc


class KimiProvider(OpenAICompatibleProvider):
    name = "kimi"

    def __init__(self) -> None:
        self.key = settings.kimi_api_key
        self.base = "https://api.moonshot.ai/v1"
        self.model = settings.kimi_model

    def available(self) -> bool:
        return bool(self.key)


class XAIProvider(OpenAICompatibleProvider):
    """Optional xAI-compatible provider used by the Grok module."""

    name = "xai"

    def __init__(self) -> None:
        self.key = settings.xai_api_key
        self.base = "https://api.x.ai/v1"
        self.model = settings.xai_model

    def available(self) -> bool:
        return bool(self.key)


class ProviderRouter:
    """Single provider registry with deterministic selection and failover."""

    # After a retryable failure (timeout, rate limit, 5xx) a provider is
    # skipped for this many seconds while another provider can answer, so a
    # provider that is down does not cost every request its full timeout.
    cooldown_seconds: float = 60.0

    def __init__(self) -> None:
        from app.model.provider import FalconProvider

        self._cooling_until: dict[str, float] = {}

        self.providers: dict[str, BaseProvider] = {
            "falcon": FalconProvider(),
            "openai": OpenAIProvider(),
            "anthropic": AnthropicProvider(),
            "gemini": GeminiProvider(),
            "kimi": KimiProvider(),
            "xai": XAIProvider(),
            "openai-compatible": OpenAICompatibleProvider(),
        }

    def available(self) -> list[str]:
        return [name for name, provider in self.providers.items() if provider.available()]

    def get(self, name: str | None = None) -> BaseProvider:
        wanted = name or settings.default_provider
        provider = self.providers.get(wanted)
        if provider and provider.available():
            return provider
        for candidate in self.providers.values():
            if candidate.available():
                return candidate
        raise ProviderError("No configured AI provider is available", retryable=False)

    def _candidate_names(self, preferred: str | None = None) -> list[str]:
        """Order providers for failover.

        Saker Core is a local template backend. It must not silently replace a
        failed cloud provider when the operator selected OpenAI/Anthropic/etc.
        Include Saker only when it is the preferred or default provider, or when
        no other provider is configured.
        """
        configured = self.available()
        default = settings.default_provider
        anchor = preferred if preferred in configured else (default if default in configured else None)
        if anchor:
            ordered = [anchor] + [name for name in configured if name != anchor]
        else:
            ordered = list(configured)
        if anchor != "falcon":
            cloud = [name for name in ordered if name != "falcon"]
            if cloud:
                return cloud
        return ordered

    def _mark_failed(self, name: str, exc: ProviderError) -> None:
        if exc.retryable:
            self._cooling_until[name] = time.monotonic() + self.cooldown_seconds

    def _mark_ok(self, name: str) -> None:
        self._cooling_until.pop(name, None)

    def _healthy_first(self, names: list[str]) -> list[str]:
        """Move providers that are cooling down to the end, keeping order."""
        now = time.monotonic()
        healthy = [n for n in names if self._cooling_until.get(n, 0.0) <= now]
        cooling = [n for n in names if n not in healthy]
        return healthy + cooling

    def generate(self, prompt: str, provider: str | None = None, **kwargs: Any) -> ProviderResponse:
        allow_fallback = kwargs.pop("allow_fallback", True)
        errors: list[str] = []
        candidates = self._candidate_names(provider)
        if not allow_fallback:
            if not provider or provider not in self.available():
                raise ProviderError("The budgeted model provider is unavailable", retryable=False)
            candidates = [provider]
        first = candidates[0] if candidates else None
        candidates = self._healthy_first(candidates)
        for name in candidates:
            try:
                options = dict(kwargs)
                if name != first:
                    options.pop("model", None)
                response = self.providers[name].generate(prompt, **options)
                self._mark_ok(name)
                return response
            except ProviderError as exc:
                self._mark_failed(name, exc)
                errors.append(f"{name}: {exc}")
                if not exc.retryable:
                    continue
        raise ProviderError("All configured AI providers failed. " + " | ".join(errors), retryable=False)

    def stream(self, prompt: str, provider: str | None = None, **kwargs: Any) -> Iterator[str]:
        names = self._candidate_names(provider)
        if not names:
            raise ProviderError("No configured AI provider is available", retryable=False)
        last_error: ProviderError | None = None
        first = names[0]
        names = self._healthy_first(names)
        for index, name in enumerate(names):
            emitted = False
            try:
                options = dict(kwargs)
                if name != first:
                    options.pop("model", None)
                for chunk in self.providers[name].stream(prompt, **options):
                    if chunk:
                        emitted = True
                        yield chunk
                self._mark_ok(name)
                return
            except ProviderError as exc:
                self._mark_failed(name, exc)
                # Never concatenate a second model's answer onto a partial stream.
                if emitted:
                    raise
                last_error = exc
                if index == len(names) - 1:
                    break
        raise last_error or ProviderError("All configured AI providers failed", retryable=False)


router = ProviderRouter()

from __future__ import annotations

from collections.abc import Iterator

from app.core.settings import settings
from app.model.backends import HuggingFaceBackend, OllamaBackend, OpenAICompatBackend
from app.model.cache import response_cache
from app.model.catalog import catalog, resolve_variant
from app.model.core import generate_core, stream_core


class FalconRuntime:
    """Select configured serving adapters, with a deterministic Core fallback."""

    def __init__(self) -> None:
        self.ollama = OllamaBackend()
        self.compat = OpenAICompatBackend()
        self.huggingface = HuggingFaceBackend()

    def status(self) -> dict[str, object]:
        local_ready = self.ollama.available() or self.compat.available()
        hf_ready = self.huggingface.available()
        models = catalog(local_ready=local_ready, hf_ready=hf_ready)
        return {
            "provider": "falcon",
            "default_model": settings.falcon_model_id,
            "backend": self.active_backend_name(),
            "models": [
                {
                    "id": item.id,
                    "name": item.name,
                    "family": item.family,
                    "variant": item.variant,
                    "description": item.description,
                    "backend": item.backend,
                    "context_window": item.context_window,
                    "local": item.local,
                    "available": item.available,
                }
                for item in models
            ],
            "local_weights": local_ready,
            "huggingface": hf_ready,
            "core": True,
            "status_scope": "backend_selection_not_inference_or_weight_verification",
            "model_provenance": {
                "ownership": "unverified",
                "weights_verified": False,
                "inference_verified": False,
                "core_kind": "deterministic_application_logic_not_trained_weights",
            },
        }

    def real_backend_available(self) -> bool:
        """True when a real model server (not the Core template logic) is reachable."""
        mode = (settings.falcon_model_backend or "auto").lower()
        return ((mode in {"ollama", "auto"} and self.ollama.available())
                or (mode in {"openai_compat", "auto"} and self.compat.available())
                or (mode in {"huggingface", "hf", "auto"} and self.huggingface.available()))

    def active_backend_name(self) -> str:
        if settings.env == "testing":
            return "core"
        mode = (settings.falcon_model_backend or "auto").lower()
        if mode == "core":
            if settings.env == "production":
                raise RuntimeError("The Core template model cannot answer users in production. Connect a model provider.")
            return "core"
        if mode in {"ollama", "auto"} and self.ollama.available():
            return "ollama"
        if mode in {"openai_compat", "auto"} and self.compat.available():
            return "openai_compat"
        if mode in {"huggingface", "hf", "auto"} and self.huggingface.available():
            return "huggingface"
        if settings.env == "production":
            # Never answer real users with template text dressed up as a model.
            raise RuntimeError("No model server is connected. Connect a model provider.")
        return "core"

    def generate(self, prompt: str, *, model: str | None = None) -> tuple[str, str]:
        chosen = model or settings.falcon_model_id
        backend = self.active_backend_name()
        # Adapter names/model aliases do not prove immutable checkpoint identity.
        # Do not reuse external inference until versioned provenance is available.
        cache_enabled = settings.falcon_enable_cache and backend == "core"
        cache_model = "core:v1:" + chosen
        if cache_enabled:
            cached = response_cache.get(prompt, cache_model)
            if cached is not None:
                return cached, "cache"
        if backend == "ollama":
            text = self.ollama.generate(prompt, model=settings.falcon_ollama_model)
        elif backend == "openai_compat":
            text = self.compat.generate(prompt, model=settings.falcon_inference_model)
        elif backend == "huggingface":
            text = self.huggingface.generate(prompt, model=settings.falcon_hf_model)
        else:
            text = generate_core(prompt, model=chosen, variant=resolve_variant(chosen))
            backend = "core"
        if cache_enabled:
            response_cache.put(prompt, cache_model, text)
        return text, backend

    def stream(self, prompt: str, *, model: str | None = None) -> Iterator[str]:
        chosen = model or settings.falcon_model_id
        backend = self.active_backend_name()
        if backend == "ollama":
            yield from self.ollama.stream(prompt, model=settings.falcon_ollama_model)
            return
        if backend == "openai_compat":
            yield from self.compat.stream(prompt, model=settings.falcon_inference_model)
            return
        if backend == "huggingface":
            yield from self.huggingface.stream(prompt, model=settings.falcon_hf_model)
            return
        yield from stream_core(prompt, model=chosen, variant=resolve_variant(chosen))


runtime = FalconRuntime()

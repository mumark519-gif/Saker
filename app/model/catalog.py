from __future__ import annotations

from dataclasses import dataclass

from app.core.settings import settings


@dataclass(frozen=True)
class FalconModel:
    id: str
    name: str
    family: str
    variant: str
    description: str
    backend: str
    context_window: int
    local: bool
    available: bool


def catalog(*, local_ready: bool = False, hf_ready: bool = False) -> list[FalconModel]:
    """Saker intelligence profiles and locally served model backends.

    K3, Fable 5, Finance, and Code are honest control-plane profiles until a
    separately trained checkpoint is configured. They share Saker's runtime
    while applying different planning, context, and verification policies.
    """
    return [
        FalconModel(
            id="falcon-k3",
            name="Saker K3",
            family="falcon-intelligence",
            variant="think",
            description="Primary Saker reasoning, research, finance, and tool-orchestration profile.",
            backend="profile",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-fable-5",
            name="Saker Fable 5",
            family="falcon-intelligence",
            variant="creative",
            description="Saker writing, synthesis, documents, presentations, and communication profile.",
            backend="profile",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-finance",
            name="Saker Finance",
            family="falcon-intelligence",
            variant="finance",
            description="Finance analysis profile with calculation and source-verification gates.",
            backend="profile",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-core",
            name="Saker Core",
            family="falcon",
            variant="balanced",
            description="Saker's onboard reasoning model. Always available in this runtime.",
            backend="core",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-core-fast",
            name="Saker Fast",
            family="falcon",
            variant="fast",
            description="Lower-latency Saker Core variant for short answers.",
            backend="core",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-core-think",
            name="Saker Think",
            family="falcon",
            variant="think",
            description="Deeper planning and analysis with Saker Core.",
            backend="core",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-code",
            name="Saker Code",
            family="falcon",
            variant="code",
            description="Saker Core tuned for software and architecture work.",
            backend="core",
            context_window=settings.max_context_tokens,
            local=True,
            available=True,
        ),
        FalconModel(
            id="falcon-local",
            name="Saker Local",
            family="falcon",
            variant="local",
            description="Open weights served through Ollama or a local OpenAI-compatible endpoint.",
            backend="local",
            context_window=settings.max_context_tokens,
            local=True,
            available=local_ready,
        ),
        FalconModel(
            id="falcon-instruct",
            name="Saker Instruct",
            family="falcon",
            variant="instruct",
            description="Hugging Face instruct weights loaded into the Saker serving module.",
            backend="huggingface",
            context_window=settings.max_context_tokens,
            local=True,
            available=hf_ready,
        ),
    ]


def resolve_variant(model_id: str | None) -> str:
    mapping = {
        "falcon-k3": "think",
        "falcon-fable-5": "creative",
        "falcon-finance": "think",
        "falcon-core": "balanced",
        "falcon-core-fast": "fast",
        "falcon-core-think": "think",
        "falcon-code": "code",
        "falcon-local": "balanced",
        "falcon-instruct": "balanced",
    }
    if not model_id:
        return mapping.get(settings.falcon_model_id, "balanced")
    return mapping.get(model_id, "balanced")

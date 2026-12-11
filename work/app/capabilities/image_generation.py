from __future__ import annotations

import base64
import binascii
import logging
from pathlib import Path
from typing import Any

from app.core.settings import settings

logger = logging.getLogger(__name__)


def _default_model() -> str:
    from app.services.media_generation import IMAGE_MODEL

    return IMAGE_MODEL  # gpt-image-1 was retired in October 2026


class ImageGenerationError(RuntimeError):
    """Raised when image generation cannot be completed."""


class ImageGenerationCapability:
    """Generate images through a configured image-capable provider.

    OpenAI is used when configured because the text-model provider abstraction
    intentionally does not pretend that image generation is the same API as
    text generation. The method returns a local artifact path plus metadata.
    """

    def generate(
        self,
        prompt: str,
        *,
        output_path: str | None = None,
        model: str | None = None,
        size: str = "1024x1024",
        quality: str = "auto",
        provider: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ImageGenerationError("Image prompt cannot be empty.")

        selected = (provider or "openai").strip().lower()
        if selected != "openai":
            raise ImageGenerationError(
                f"Image generation provider '{selected}' is not supported by the "
                "current binary-artifact adapter."
            )

        if not settings.openai_api_key:
            raise ImageGenerationError(
                "OPENAI_API_KEY is not configured for image generation."
            )

        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=settings.openai_api_key,
                timeout=settings.ai_timeout,
                max_retries=0,
            )
            response = client.images.generate(
                model=model or _default_model(),
                prompt=prompt,
                size=size,
                quality=quality,
            )
        except Exception as exc:
            logger.exception("Configured image provider failed.")
            raise ImageGenerationError(
                "The configured image provider could not generate this image. Please retry."
            ) from exc

        data = getattr(response, "data", None) or []
        if not data:
            raise ImageGenerationError("Image provider returned no image data.")

        item = data[0]
        b64 = getattr(item, "b64_json", None)
        remote_url = getattr(item, "url", None)

        if output_path is None:
            output_path = str(
                Path(settings.file_storage_path).parent / "generated" / "falcon-image.png"
            )

        destination = Path(output_path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)

        if b64:
            try:
                payload = base64.b64decode(b64, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ImageGenerationError("Provider returned invalid image data.") from exc
            destination.write_bytes(payload)
            return {
                "status": "complete",
                "provider": selected,
                "model": model or _default_model(),
                "path": str(destination),
                "bytes": len(payload),
            }

        # Some provider configurations return a temporary URL instead of b64.
        if remote_url:
            # A temporary provider URL is not a durable Library artifact. Do
            # not claim completion until binary content has been stored in the
            # user's owned artifact area.
            raise ImageGenerationError(
                "The image provider returned a temporary link instead of a persistent artifact."
            )

        raise ImageGenerationError("Provider returned neither image bytes nor a URL.")

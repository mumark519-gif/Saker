from __future__ import annotations

from pathlib import Path
from typing import Any


class PresentationCapability:
    """Inspect and create basic PowerPoint artifacts."""

    def inspect(self, path: str) -> dict[str, Any]:
        from pptx import Presentation

        target = Path(path).expanduser().resolve()
        presentation = Presentation(target)
        return {
            "path": str(target),
            "slides": len(presentation.slides),
            "titles": [
                slide.shapes.title.text if slide.shapes.title else None
                for slide in presentation.slides
            ],
        }

    def create(
        self,
        slides: list[dict[str, Any]],
        output_path: str,
        *,
        approved: bool = False,
    ) -> str:
        if not approved:
            raise PermissionError("Creating files requires explicit approval.")
        if not isinstance(slides, list) or not slides:
            raise ValueError("At least one slide is required.")

        from pptx import Presentation

        presentation = Presentation()
        # Remove the default slide if present.
        while presentation.slides:
            relation = presentation.slides._sldIdLst[-1]
            presentation.part.drop_rel(relation.rId)
            del presentation.slides._sldIdLst[-1]

        for spec in slides:
            title = str(spec.get("title", ""))
            body = str(spec.get("body", ""))
            slide = presentation.slides.add_slide(presentation.slide_layouts[1])
            slide.shapes.title.text = title
            slide.placeholders[1].text = body

        target = Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        presentation.save(target)
        return str(target)

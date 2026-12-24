"""PowerPoint decks as text: each slide's title, text, tables and speaker notes, in order."""
from __future__ import annotations


def _shape_text(shape) -> list[str]:
    out: list[str] = []
    if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
        out.append(shape.text_frame.text.strip())
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            out.append(" | ".join(cell.text.strip() for cell in row.cells))
    if getattr(shape, "shape_type", None) == 6:  # a group: its shapes, in order
        for child in shape.shapes:
            out += _shape_text(child)
    return out


def load_pptx(filepath: str) -> dict:
    from pptx import Presentation

    deck = Presentation(filepath)
    slides = []
    for number, slide in enumerate(deck.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            lines += _shape_text(shape)
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        text = "\n".join(lines)
        if notes:
            text += f"\nSpeaker notes: {notes}"
        slides.append({"slide": number, "text": text})
    content = "\n\n".join(f"[Slide {s['slide']}]\n{s['text']}".rstrip() for s in slides)
    core = deck.core_properties
    return {"type": "pptx", "content": content, "slides": slides, "page_count": len(slides),
            "metadata": {"title": core.title, "author": core.author, "slide_count": len(slides)}}

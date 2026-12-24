from docx import Document


def _blocks(document):
    """Paragraphs and tables in the order they appear in the document (python-docx lists them apart)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, document)
        elif tag == "tbl":
            yield Table(child, document)


def _table_text(table) -> str:
    rows = []
    for row in table.rows:
        cells, last = [], None
        for cell in row.cells:
            if cell._tc is last:  # a merged cell repeats; show it once
                continue
            last = cell._tc
            cells.append(" ".join(cell.text.split()))
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def load_docx(filepath: str):
    document = Document(filepath)

    paragraphs = []
    for index, block in enumerate(_blocks(document), start=1):
        if hasattr(block, "rows"):
            text = _table_text(block)
        else:
            text = block.text.strip()
            style = (getattr(block.style, "name", "") or "") if text else ""
            if style.startswith("Heading") and text:
                level = style.removeprefix("Heading").strip()
                text = f"{'#' * int(level) if level.isdigit() and int(level) <= 6 else '#'} {text}"
        if text:
            paragraphs.append({"paragraph": index, "text": text})

    core = document.core_properties

    return {
        "type": "docx",
        "paragraphs": paragraphs,
        "metadata": {
            "title": core.title,
            "author": core.author,
            "subject": core.subject,
            "keywords": core.keywords,
            "category": core.category,
        },
        "paragraph_count": len(paragraphs),
    }

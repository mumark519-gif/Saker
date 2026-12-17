"""Slides with pictures, charts, big numbers and tables: kept, shown on share links, exported to real PowerPoint."""
from __future__ import annotations

import base64
import io
import json

from PIL import Image

from app.services import live_files, slide_parts


def _png() -> str:
    out = io.BytesIO()
    Image.new("RGB", (400, 300), (32, 180, 134)).save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


DECK = {"theme": "dark", "slides": [
    {"layout": "title", "title": "FreshNow", "body": "Groceries in 30 minutes", "image": _png()},
    {"layout": "stats", "title": "The market", "body": "PKR 12B | Peshawar groceries\n4.5M | people\n30 min | delivery"},
    {"layout": "chart", "title": "Revenue", "body": "- Break even in year 2",
     "chart": {"type": "bar", "data": "Year,Revenue,Costs\n2026,12,20\n2027,45,38\n2028,110,70"}},
    {"layout": "chart", "title": "Mix", "chart": {"type": "pie", "data": "Item,Share\nFruit,40\nVeg,35\nDairy,25"}},
    {"layout": "content", "title": "Competition", "body": "| Who | Time |\n|---|---|\n| Us | 30 min |\n| Them | 2 hours |"},
    {"layout": "image", "title": "Why now", "image": "http://127.0.0.1/x.png"},  # not https: no picture, so a title slide
    {"layout": "chart", "title": "Empty"},  # no data: bullets
    {"layout": "spin", "title": "Unknown layout"},
]}


def test_rich_slides_are_kept_and_checked():
    data = json.loads(live_files.normalize("slides", json.dumps(DECK)))
    layouts = [s["layout"] for s in data["slides"]]
    assert layouts == ["title", "stats", "chart", "chart", "content", "title", "content", "content"]
    assert data["slides"][0]["image"].startswith("data:image/png;base64,")
    assert "image" not in data["slides"][5]
    assert data["slides"][2]["chart"]["type"] == "bar"
    text = live_files.as_text("slides", json.dumps(data))
    assert "a picture Saker embedded" in text and "[chart: bar]" in text and "base64" not in text


def test_share_page_draws_pictures_charts_numbers_and_tables():
    page = live_files.page_html("slides", live_files.normalize("slides", json.dumps(DECK)), "Deck")
    assert "<img src='data:image/png;base64," in page
    assert page.count("<svg") >= 2 and "<path" in page  # bar chart and pie
    assert "<b>PKR 12B</b><span>Peshawar groceries</span>" in page
    assert "<table>" in page and "<td>30 min</td>" in page


def test_powerpoint_has_real_charts_tables_and_pictures():
    from pptx import Presentation

    out = live_files.export_pptx(live_files.normalize("slides", json.dumps(DECK)), "Deck")
    deck = Presentation(io.BytesIO(out))
    shapes = [shape for slide in deck.slides for shape in slide.shapes]
    assert sum(1 for s in shapes if s.has_chart) == 2
    assert sum(1 for s in shapes if s.has_table) == 1
    assert sum(1 for s in shapes if s.shape_type == 13) == 1  # the embedded picture (13 = picture)
    texts = " ".join(s.text_frame.text for s in shapes if s.has_text_frame)
    assert "PKR 12B" in texts and "Peshawar groceries" in texts


def test_pictures_from_private_addresses_are_never_fetched():
    assert slide_parts.image_bytes("https://127.0.0.1/a.png") is None
    assert slide_parts.image_bytes("https://localhost/a.png") is None
    assert slide_parts.clean_image("javascript:alert(1)") == ""
    assert slide_parts.clean_image("data:image/svg+xml;base64,PHN2Zz4=") == ""  # no SVG: it can carry script


def test_saker_can_put_a_picture_it_made_on_a_slide(tmp_path, monkeypatch):
    from app.services import agent_loop

    pic = tmp_path / "hero.png"
    Image.new("RGB", (2400, 1600), (200, 60, 60)).save(pic)
    monkeypatch.setattr(agent_loop, "_media_inputs", lambda db, job, names: [(names[0], str(pic))])
    content = json.dumps({"slides": [{"layout": "image", "title": "Hi", "image": "hero.png"}]})
    out = json.loads(agent_loop._embed_pictures(None, None, "slides", content))
    src = out["slides"][0]["image"]
    assert src.startswith("data:image/jpeg;base64,") and len(src) < slide_parts.MAX_IMAGE_CHARS
    with Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1]))) as img:
        assert max(img.size) <= 1600


def test_long_text_shrinks_to_fit():
    short = {"body": "- one\n- two"}
    long = {"body": "word " * 90}
    beside_chart = {"body": "word " * 50, "chart": {"type": "bar", "data": "a,b\nx,1"}}
    assert slide_parts.density(short) == 1.0
    assert slide_parts.density(long) == 0.8
    assert slide_parts.density(beside_chart) == 0.8
    deck = live_files.normalize("slides", json.dumps({"slides": [{"layout": "content", "title": "T", "body": "word " * 200}]}))
    assert "--shrink:0.64" in live_files.page_html("slides", deck, "D")

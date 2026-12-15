"""Shopping cards: what Saker sends is checked, one top pick, photos filled from the store page."""
import pytest

from app.services import agent_loop, shopping


def test_products_are_cleaned_and_one_top_pick_kept(monkeypatch):
    monkeypatch.setattr(shopping, "page_image", lambda url: "https://cdn.shop.example/p.jpg")
    text, shown = agent_loop.run_tool(None, None, "show_products", {"title": "Headphones", "products": [
        {"name": "A", "url": "https://shop.example/a", "price": "$99", "rating": 4.6, "reviews": 1200, "pros": ["Light"], "top_pick": True},
        {"name": "B", "url": "javascript:alert(1)"},
        {"name": "C", "url": "https://www.other.example/c", "rating": 9, "top_pick": True, "image": "https://img.example/c.png"},
    ]})
    names = [p["name"] for p in shown["products"]]
    assert names == ["A", "C"]  # no link, no card
    a, c = shown["products"]
    assert a["top_pick"] and not c["top_pick"] and a["image"] == "https://cdn.shop.example/p.jpg"
    assert "rating" not in c and c["store"] == "other.example" and c["image"] == "https://img.example/c.png"
    assert "No confirmed price for: C" in text


def test_nothing_usable_is_an_error_the_model_sees():
    text, _ = agent_loop.run_tool(None, None, "show_products", {"products": [{"name": "x", "url": ""}]})
    assert "at least one product" in text


def test_page_image_reads_og_image_and_skips_private_addresses(monkeypatch):
    class Resp:
        url = "https://shop.example/a"

        def iter_content(self, n):
            yield b'<html><head><meta property="og:image" content="/img/a.jpg?x=1&amp;y=2"></head>'

        def close(self):
            pass

    from app.services import work_browser
    monkeypatch.setattr(work_browser, "_safe_url", lambda u: u)
    monkeypatch.setattr(shopping.requests, "get", lambda *a, **k: Resp())
    assert shopping.page_image("https://shop.example/a") == "https://shop.example/img/a.jpg?x=1&y=2"
    monkeypatch.undo()
    assert shopping.page_image("http://127.0.0.1/a") == ""


def test_clean_requires_name_and_link():
    with pytest.raises(shopping.ShoppingError):
        shopping.clean([{"name": "", "url": "https://x.example"}])

from app.config import get_settings
from app.services import plans


def _features(payload):
    return {row["feature"] for row in payload["matrix"]} | {item["q"] for item in payload["faq"]}


def test_pricing_hides_desktop_and_sandbox_rows_when_not_offered(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "desktop_app_available", False)
    monkeypatch.setattr(settings, "sandbox_enabled", False)
    payload = plans.pricing_payload()
    assert "Saker Editor, the desktop app for Windows, macOS and Linux" not in _features(payload)
    assert "Is there a desktop app?" not in _features(payload)
    assert "Tests run in isolated sandboxes" not in _features(payload)
    code_faq = next(item for item in payload["faq"] if item["q"] == "How does Saker use my data?")
    assert "sandbox" not in code_faq["a"]


def test_pricing_lists_them_when_offered(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "desktop_app_available", True)
    monkeypatch.setattr(settings, "sandbox_enabled", True)
    features = _features(plans.pricing_payload())
    assert {"Saker Editor, the desktop app for Windows, macOS and Linux", "Tests run in isolated sandboxes"} <= features

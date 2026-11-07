from __future__ import annotations

from pathlib import Path

import pytest


def test_file_capability_is_sandboxed(tmp_path: Path):
    from app.capabilities.files import FileCapability

    capability = FileCapability(str(tmp_path / "sandbox"))

    with pytest.raises(PermissionError):
        capability.write("../escape.txt", "blocked", approved=True)

    with pytest.raises(PermissionError):
        capability.write("safe.txt", "blocked")

    written = capability.write("safe.txt", "hello", approved=True)
    assert Path(written).read_text(encoding="utf-8") == "hello"
    assert capability.read("safe.txt") == "hello"


def test_spreadsheet_csv_inspection(tmp_path: Path):
    from app.capabilities.spreadsheets import SpreadsheetCapability

    source = tmp_path / "data.csv"
    source.write_text("name,value\nalpha,10\nbeta,20\n", encoding="utf-8")

    result = SpreadsheetCapability().inspect(str(source))
    assert result["type"] == "csv"
    assert result["rows"] == 3
    assert result["columns"] == 2


def test_browser_rejects_non_http_urls():
    from app.capabilities.browser import BrowserCapability

    result = BrowserCapability().open("file:///etc/passwd")
    assert result["success"] is False


def test_image_generation_requires_provider(monkeypatch):
    from types import SimpleNamespace

    import app.capabilities.image_generation as image_generation
    from app.capabilities.image_generation import ImageGenerationCapability, ImageGenerationError

    monkeypatch.setattr(image_generation, "settings", SimpleNamespace(openai_api_key=None, ai_timeout=1, file_storage_path="data/uploads"))
    with pytest.raises(ImageGenerationError):
        ImageGenerationCapability().generate("a falcon flying over a city")


def test_image_generation_writes_base64(monkeypatch, tmp_path):
    import base64
    from types import SimpleNamespace

    import app.capabilities.image_generation as image_generation
    from app.capabilities.image_generation import ImageGenerationCapability

    payload = b"fake-png"
    monkeypatch.setattr(image_generation, "settings", SimpleNamespace(openai_api_key="test-key", ai_timeout=1, file_storage_path="data/uploads"))

    class FakeImages:
        def generate(self, **kwargs):
            return SimpleNamespace(
                data=[SimpleNamespace(b64_json=base64.b64encode(payload).decode())]
            )

    class FakeClient:
        def __init__(self, **kwargs):
            self.images = FakeImages()

    monkeypatch.setitem(__import__("sys").modules, "openai", SimpleNamespace(OpenAI=FakeClient))

    destination = tmp_path / "image.png"
    result = ImageGenerationCapability().generate(
        "test",
        output_path=str(destination),
    )

    assert result["status"] == "complete"
    assert destination.read_bytes() == payload


def test_image_generation_hides_provider_errors(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import app.capabilities.image_generation as image_generation
    from app.capabilities.image_generation import ImageGenerationCapability, ImageGenerationError

    monkeypatch.setattr(image_generation, "settings", SimpleNamespace(openai_api_key="secret-key", ai_timeout=1, file_storage_path="data/uploads"))

    class FakeImages:
        def generate(self, **kwargs):
            raise RuntimeError("credential secret-key rejected")

    class FakeClient:
        def __init__(self, **kwargs):
            self.images = FakeImages()

    monkeypatch.setitem(__import__("sys").modules, "openai", SimpleNamespace(OpenAI=FakeClient))
    with pytest.raises(ImageGenerationError) as raised:
        ImageGenerationCapability().generate("test", output_path=str(tmp_path / "image.png"))
    assert "secret-key" not in str(raised.value)


def test_image_generation_does_not_claim_temporary_url_as_saved(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import app.capabilities.image_generation as image_generation
    from app.capabilities.image_generation import ImageGenerationCapability, ImageGenerationError

    monkeypatch.setattr(image_generation, "settings", SimpleNamespace(openai_api_key="test-key", ai_timeout=1, file_storage_path="data/uploads"))

    class FakeImages:
        def generate(self, **kwargs):
            return SimpleNamespace(data=[SimpleNamespace(b64_json=None, url="https://provider.invalid/temporary")])

    class FakeClient:
        def __init__(self, **kwargs):
            self.images = FakeImages()

    monkeypatch.setitem(__import__("sys").modules, "openai", SimpleNamespace(OpenAI=FakeClient))
    with pytest.raises(ImageGenerationError, match="temporary link"):
        ImageGenerationCapability().generate("test", output_path=str(tmp_path / "image.png"))
    assert not (tmp_path / "image.png").exists()


def test_image_artifact_api_never_exposes_server_path(monkeypatch, tmp_path):
    import app.api.artifacts as artifacts

    owner_root = tmp_path / "owner"
    owner_root.mkdir()
    monkeypatch.setattr(artifacts, "user_root", lambda _username: owner_root)

    def generated(self, prompt, *, output_path, size, quality):
        path = Path(output_path)
        path.write_bytes(b"saved-image")
        return {
            "status": "complete",
            "provider": "fixture",
            "model": "fixture-image",
            "path": str(path),
            "url": "https://provider.invalid/temporary",
        }

    monkeypatch.setattr(artifacts.ImageGenerationCapability, "generate", generated)
    result = artifacts.generate_image(artifacts.ImageRequest(prompt="A falcon"), "owner")
    assert result["status"] == "complete"
    assert result["provider"] == "fixture"
    assert result["download"].startswith("/api/v1/artifacts/")
    assert "path" not in result
    assert "url" not in result
    assert str(tmp_path) not in str(result)

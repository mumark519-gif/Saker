"""Attached files reach the model: images as images, PDFs and text as text."""

import base64
import uuid

from app.ai.adapters import _anthropic_messages, _google_contents, _openai_messages
from app.services import attachments
from app.services import files as file_service

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _pdf(text: str) -> bytes:
    stream = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


def test_images_pdfs_and_text_are_read():
    pid = uuid.uuid4()
    root = file_service.project_root(pid) / ".saker" / "uploads"
    root.mkdir(parents=True, exist_ok=True)
    (root / "error.png").write_bytes(PNG)
    (root / "spec.pdf").write_bytes(_pdf("Hello PDF"))
    (root / "log.txt").write_text("Traceback: KeyError 'user'\n")
    (root / "blob.bin").write_bytes(b"\x00\x01\x02")
    text, images = attachments.load(uuid.uuid4(), pid, [
        ".saker/uploads/error.png", ".saker/uploads/spec.pdf", ".saker/uploads/log.txt", ".saker/uploads/blob.bin",
        "../../etc/passwd",
    ])
    assert len(images) == 1 and images[0]["media_type"] == "image/png" and base64.b64decode(images[0]["data"]) == PNG
    assert "Hello PDF" in text and "KeyError 'user'" in text
    assert "binary file" in text and "couldn't be opened" in text


def test_uploads_without_a_project_and_no_escape():
    from app.config import get_settings

    uid = uuid.uuid4()
    up = get_settings().workspace_path / "_uploads" / str(uid)
    up.mkdir(parents=True, exist_ok=True)
    (up / "ab12_shot.png").write_bytes(PNG)
    text, images = attachments.load(uid, None, ["ab12_shot.png", "../other/secret.png"])
    assert len(images) == 1 and "couldn't be opened" in text


def test_every_provider_gets_the_image():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "what's wrong?", "images": [{"media_type": "image/png", "data": "AAA"}]}]
    o = _openai_messages(msgs)
    assert o[1]["content"][1]["image_url"]["url"] == "data:image/png;base64,AAA" and "images" not in o[1]
    a = _anthropic_messages(msgs)
    assert len(a) == 1 and a[0]["content"][0]["source"]["data"] == "AAA" and a[0]["content"][1]["text"] == "what's wrong?"
    g = _google_contents(msgs)
    assert len(g) == 1 and g[0]["parts"][1]["inline_data"]["data"] == "AAA"  # system text goes to systemInstruction
    plain = _openai_messages([{"role": "user", "content": "hi"}])
    assert plain == [{"role": "user", "content": "hi"}]

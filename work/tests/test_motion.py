"""Motion: short animated videos Saker makes, plays in the chat, shares and saves as MP4."""
from __future__ import annotations

import json
import os
import shutil

import pytest
from auth_support import _auth
from fastapi import HTTPException

from app.services import motion

FILM = {"size": "9:16", "theme": "dark", "scenes": [
    {"duration": 2, "background": ["#1f1e1d", "#20b486"], "elements": [
        {"type": "title", "text": "Hello <there>", "y": 0.4},
        {"type": "counter", "value": 120, "prefix": "$", "at": 0.3},
        {"type": "image", "src": "http://127.0.0.1/secret.png"},  # not https: dropped
        {"type": "bars", "items": [{"label": "A", "value": 3}, {"label": "B", "value": 5}]}]},
    {"duration": 99, "transition": "spin", "elements": [{"type": "nonsense", "text": "x", "x": "far"}]}]}


def test_films_are_checked_and_tidied():
    data = json.loads(motion.normalize(json.dumps(FILM)))
    assert data["size"] == "9:16" and len(data["scenes"]) == 2
    first, second = data["scenes"]
    assert [e["type"] for e in first["elements"]] == ["title", "counter", "bars"]
    assert second["duration"] == 30 and second["transition"] == "fade"
    assert second["elements"][0]["type"] == "text" and second["elements"][0]["x"] == 0.5
    assert motion.duration(json.dumps(data)) == 32
    for bad in ("not json", "{}", '{"scenes": []}'):
        with pytest.raises(HTTPException):
            motion.normalize(bad)


def test_films_stop_at_ninety_seconds():
    long = {"scenes": [{"duration": 30} for _ in range(5)]}
    assert motion.duration(motion.normalize(json.dumps(long))) == 90


def test_player_page_is_safe_and_complete():
    page = motion.page_html(motion.normalize(json.dumps(FILM)), "My <film>")
    assert "<title>My &lt;film&gt;</title>" in page and "window.sakerMotion" in page
    assert "</script><" not in page.split("window.SAKER_MOTION = ", 1)[1].split(";</script>", 1)[0]


def test_saker_makes_shares_and_reads_a_video(client):
    _, owner = _auth(client)
    project = client.post("/projects", headers=owner, json={"name": "Films", "description": ""}).json()
    made = client.post("/artifacts/editable", headers=owner, json={
        "title": "Launch clip", "kind": "motion", "project_id": project["id"], "content": json.dumps(FILM)})
    assert made.status_code in (200, 201), made.text
    item = made.json()
    token = client.post(f"/artifacts/editable/{item['id']}/share", headers=owner, json={"on": True}).json()["share_path"].rsplit("/", 1)[1]
    page = client.get(f"/api/v1/public/pages/{token}").text
    assert "sakerMotion" in page and "Hello" in page
    wrong = client.get(f"/artifacts/editable/{item['id']}/export/pptx", headers=owner)
    assert wrong.status_code == 422


CHROME = shutil.which("google-chrome") or shutil.which("chromium")


@pytest.mark.skipif(not CHROME or os.environ.get("SKIP_VIDEO_EXPORT"), reason="needs Chrome")
def test_exports_a_real_mp4():
    film = motion.normalize(json.dumps({"size": "16:9", "scenes": [
        {"duration": 1, "elements": [{"type": "title", "text": "Saker"}]},
        {"duration": 1, "transition": "slide", "background": "#20b486", "elements": [{"type": "emoji", "text": "🚀"}]}]}))
    data = motion.export_mp4(film, "Test", fps=12, executable=CHROME)
    assert data[4:8] == b"ftyp" and len(data) > 2000

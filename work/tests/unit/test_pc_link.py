"""Computer use on the person's own computer through Saker for desktop."""
import json

import pytest

from app.database import SessionLocal
from app.models import ChromeCommand, User
from app.services import agent_loop, chrome_link, pc_link


def _user(db, name):
    if not db.get(User, name):
        db.add(User(username=name, email=f"{name}@example.com", password="x"))
        db.commit()


def test_steps_are_checked_before_they_reach_the_computer():
    assert pc_link.clean_args({"action": "click", "x": 10, "y": 20}) == ("click", {"x": 10, "y": 20})
    assert pc_link.clean_args({"action": "key", "keys": "Ctrl+S"}) == ("key", {"keys": "ctrl+s"})
    assert pc_link.clean_args({"action": "open_app", "name": "Excel; rm -rf /"})[1]["name"] == "Excel rm -rf"
    assert pc_link.clean_args({"action": "scroll", "x": 1, "y": 1, "amount": 99})[1]["amount"] == 10
    for bad in ({"action": "click"}, {"action": "key", "keys": "ctrl+$(x)"}, {"action": "format_disk"},
                {"action": "click", "x": -5, "y": 3}, {"action": "type", "text": ""}):
        with pytest.raises(chrome_link.ChromeError):
            pc_link.clean_args(bad)


def test_pc_and_chrome_links_are_separate_and_steps_round_trip():
    with SessionLocal() as db:
        _user(db, "pc_owner")
        assert not pc_link.enabled(db, "pc_owner")
        token = chrome_link.pair(db, chrome_link.new_code(db, "pc_owner", "pc"), "Umar-PC (Windows)")
        assert pc_link.enabled(db, "pc_owner") and not chrome_link.enabled(db, "pc_owner")
        assert [d["kind"] for d in chrome_link.devices(db, "pc_owner")] == ["pc"]
        device = chrome_link.device_for(db, token)
        chrome_link.next_command(db, device, wait=0)  # online now

        # The app answers the step as soon as it's queued.
        real_queue = chrome_link.queue_and_wait

        def answer(db_, dev, username, action, clean, wait=45.0, *, who="Chrome"):
            assert (dev.kind, action, clean, who) == ("pc", "screenshot", {}, "the computer")
            return {"image": "data:image/jpeg;base64,QUJD", "width": 1280, "height": 720}

        chrome_link.queue_and_wait = answer
        try:
            out = pc_link.run(db, "pc_owner", {"action": "screenshot"})
        finally:
            chrome_link.queue_and_wait = real_queue
        assert out["width"] == 1280
        assert "1280x720" in pc_link.describe("screenshot", out)
        assert db.query(ChromeCommand).count() == 0


def test_no_linked_computer_gives_a_clear_message():
    with SessionLocal() as db:
        _user(db, "pc_nobody")
        with pytest.raises(chrome_link.ChromeError, match="Your computer"):
            pc_link.run(db, "pc_nobody", {"action": "screenshot"})


def test_the_agent_asks_once_per_task_and_sees_the_screen(monkeypatch):
    monkeypatch.setattr(pc_link, "run", lambda db, u, a: {"image": "data:image/jpeg;base64,QUJD", "width": 1280, "height": 720})

    class Job:
        username = "pc_owner"
        plan_json: dict = {}

    job = Job()
    monkeypatch.setattr(agent_loop, "flag_modified", lambda *a: None)
    text, shown = agent_loop.run_tool(None, job, "control_computer", {"action": "screenshot"})
    assert shown["image"] == {"media_type": "image/jpeg", "data": "QUJD"} and "1280x720" in text
    assert job.plan_json.get("pc_ok") is True
    assert agent_loop.LABELS["control_computer"] == "Used your computer"
    assert json.dumps(pc_link.SPEC)  # a valid tool spec

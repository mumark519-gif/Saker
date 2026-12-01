from types import SimpleNamespace

import pytest

from app.models import SkillInstallation
from app.services.skill_service import discover_enabled_skills


def test_discovery_is_owned_current_and_revocable(registered_user, db_session):
    owner = registered_user["username"]
    row = SkillInstallation(username=owner, skill_id="deep-research", enabled=1,
                            installed_version="1.0.0")
    db_session.add(row)
    db_session.commit()
    available = discover_enabled_skills(db_session, owner)
    assert [skill["id"] for skill in available] == ["deep-research"]
    assert available[0]["status"] == "response_only"
    assert available[0]["grants_tool_permissions"] is False
    assert discover_enabled_skills(db_session, "other-owner") == []
    row.installed_version = "old"
    db_session.commit()
    assert discover_enabled_skills(db_session, owner) == []
    row.installed_version = "1.0.0"
    row.enabled = 0
    db_session.commit()
    assert discover_enabled_skills(db_session, owner) == []


@pytest.mark.parametrize("incognito", [False, True])
def test_chat_preparation_uses_owned_discovery_and_isolates_private_chat(
    registered_user, db_session, monkeypatch, incognito,
):
    from app.services import chat_service

    owner = registered_user["username"]
    db_session.add(SkillInstallation(username=owner, skill_id="deep-research",
                                    enabled=1, installed_version="1.0.0"))
    db_session.commit()
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: None)
    monkeypatch.setattr(chat_service, "load_chat_history", lambda **kwargs: [])
    monkeypatch.setattr(chat_service, "search_memories", lambda *args: [])
    monkeypatch.setattr(chat_service, "search_documents", lambda *args: [])
    monkeypatch.setattr(chat_service, "create_plan", lambda *args: {})
    captured = {}

    def prepare(message, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(prompt="prepared")

    monkeypatch.setattr(chat_service.falcon_own_module, "prepare", prepare)
    request = SimpleNamespace(chat_id=987654, message="Research this topic", incognito=incognito,
                              available_skills=[{"id": "forged", "grants_tool_permissions": True}])
    chat_service._prepare_chat_context(request, owner, db_session)
    skills = captured["extra"]["available_skills"]
    assert [skill["id"] for skill in skills] == ([] if incognito else ["deep-research"])
    assert all(skill["grants_tool_permissions"] is False for skill in skills)

from app.agent.engine import READ_ONLY_TOOLS, WRITE_TOOLS, _allowed_tools_for_mode


def test_ask_and_review_are_read_only():
    # Read-only modes can read the project and use memory (which doesn't change the project), nothing else.
    assert _allowed_tools_for_mode("ask") == set(READ_ONLY_TOOLS) | {"remember", "forget"}
    assert _allowed_tools_for_mode("review") == set(READ_ONLY_TOOLS) | {"remember", "forget"}
    assert "write_file" not in _allowed_tools_for_mode("ask")
    assert "run_terminal" not in _allowed_tools_for_mode("review")


def test_plan_blocks_writes():
    allowed = _allowed_tools_for_mode("plan")
    assert allowed is not None
    assert WRITE_TOOLS.isdisjoint(allowed)


def test_agent_and_debug_unrestricted():
    assert _allowed_tools_for_mode("agent") is None
    assert _allowed_tools_for_mode("debug") is None


def test_conversations_list(auth_client):
    chat = auth_client.post(
        "/api/ai/chat",
        json={"message": "hello saker", "model_id": "openai:gpt-6.2-sol", "mode": "ask"},
    )
    # May 503 without keys — still list endpoint must work
    listed = auth_client.get("/api/ai/conversations")
    assert listed.status_code == 200
    assert "conversations" in listed.json()
    if chat.status_code == 200:
        cid = chat.json()["conversation_id"]
        got = auth_client.get(f"/api/ai/conversations/{cid}")
        assert got.status_code == 200
        assert len(got.json()["messages"]) >= 1


def test_mcp_crud(auth_client):
    import app.db as db_mod
    from app.models import PlanTier, User

    with db_mod.SessionLocal() as db:
        for u in db.query(User).all():
            u.plan = PlanTier.pro
        db.commit()
    res = auth_client.post(
        "/api/mcp/servers",
        json={"name": "demo", "transport": "stdio", "command": "echo mcp", "enabled": True},
    )
    assert res.status_code == 200, res.text
    sid = res.json()["id"]
    probe = auth_client.post(f"/api/mcp/servers/{sid}/probe")
    assert probe.status_code == 200
    assert probe.json()["status"] == "disconnected"
    listed = auth_client.get("/api/mcp/servers")
    assert any(s["id"] == sid for s in listed.json()["servers"])
    assert auth_client.delete(f"/api/mcp/servers/{sid}").status_code == 200


def test_automations_crud(auth_client):
    res = auth_client.post(
        "/api/automations",
        json={"name": "nightly review", "prompt": "Review recent diffs", "kind": "rule", "trigger": "manual"},
    )
    assert res.status_code == 200, res.text
    aid = res.json()["id"]
    listed = auth_client.get("/api/automations")
    assert any(a["id"] == aid for a in listed.json()["automations"])
    assert auth_client.delete(f"/api/automations/{aid}").status_code == 200


def test_preferences_persist(auth_client):
    put = auth_client.put("/api/preferences", json={"data": {"privacy_mode": True, "editor_font_size": 14}})
    assert put.status_code == 200
    got = auth_client.get("/api/preferences")
    assert got.status_code == 200
    assert got.json()["data"]["privacy_mode"] is True

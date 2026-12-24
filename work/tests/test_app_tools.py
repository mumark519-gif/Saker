"""Connected apps that keep working: many apps at once, the app's own errors, expired sign-ins, brief outages."""
from __future__ import annotations

import httpx
import pytest
from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_loop, mcp_bridge


def _server(name: str, verbs: list[str], things: list[str]) -> dict:
    tools = []
    for verb in verbs:
        for thing in things:
            tools.append({"name": f"{verb}_{thing}", "description": f"{verb.title()} a {thing} in {name}.",
                          "read_only": verb in {"get", "list", "search"},
                          "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}}})
    return {"name": name, "tools": tools}


VERBS = ["get", "list", "search", "create", "update", "delete"]
MANY = [
    _server("linear", VERBS, ["issue", "project", "cycle", "team", "comment"]),        # 30 tools
    _server("atlassian", VERBS, ["ticket", "board", "sprint", "space", "page"]),        # 30 tools
    _server("notion", VERBS, ["database", "block", "workspace", "user", "view"]),       # 30 tools
]


def _connect(monkeypatch, found, calls=None):
    monkeypatch.setattr(mcp_bridge, "enabled", lambda: True)
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, user, **_: found)
    if calls is not None:
        monkeypatch.setattr(mcp_bridge, "call", lambda db, user, server, tool, args, *, allow_write:
                            calls.append((server, tool, args, allow_write)) or {"result": {"content": [
                                {"type": "text", "text": f"{tool} done"}]}})


def _app_tools(names):
    return [n for n in names if n.startswith(agent_loop.MCP_PREFIX)]


def test_few_tools_are_all_offered_without_a_search_tool(client, monkeypatch):
    _connect(monkeypatch, [MANY[0]])
    model = FakeModel([[_text("Done.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "Look at my issues")
    offered = model.calls[0]["tools"]
    assert len(_app_tools(offered)) == 30
    assert agent_loop.FIND_APP_TOOLS not in offered


def test_many_apps_offer_the_relevant_tools_and_keep_every_app_in_view(client, monkeypatch):
    _connect(monkeypatch, MANY)
    model = FakeModel([[_text("Done.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "Create a Linear issue for the login bug and add a comment")
    offered = model.calls[0]["tools"]
    apps = _app_tools(offered)
    assert len(apps) == agent_loop.MAX_APP_TOOLS  # 90 connected; the prompt stays small
    assert "app__linear__create_issue" in apps and "app__linear__create_comment" in apps
    for server in ("linear", "atlassian", "notion"):  # no app silently disappears
        assert sum(a.startswith(f"app__{server}__") for a in apps) >= 2
    assert agent_loop.FIND_APP_TOOLS in offered


def test_find_app_tools_loads_a_hidden_tool_for_the_next_step(client, monkeypatch):
    calls = []
    _connect(monkeypatch, MANY, calls)
    model = FakeModel([
        [_tool(agent_loop.FIND_APP_TOOLS, {"query": "update sprint", "app": "atlassian"})],
        [_tool("app__atlassian__get_sprint", {"id": "S-4"}, "tu_2")],
        [_text("Sprint S-4 ends Friday.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "Create a Linear issue for the login bug")
    assert "app__atlassian__update_sprint" not in model.calls[0]["tools"]
    assert "app__atlassian__update_sprint" in model.calls[1]["tools"]  # loaded by the search
    assert "app__atlassian__get_sprint" in model.calls[1]["tools"]
    found = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert "app__atlassian__update_sprint" in found and "waits for the OK" in found
    assert job["status"] == "completed", job.get("error")
    assert calls == [("atlassian", "get_sprint", {"id": "S-4"}, False)]
    labels = [e.get("label") for e in job["agent"]["transcript"] if e["type"] == "tool"]
    assert labels == ["Looked through your apps", "Used Jira and Confluence"]


def test_a_loaded_write_tool_still_waits_for_approval(client, monkeypatch):
    calls = []
    _connect(monkeypatch, MANY, calls)
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([
        [_tool(agent_loop.FIND_APP_TOOLS, {"query": "delete board"})],
        [_tool("app__atlassian__delete_board", {"id": "B-1"}, "tu_2")],
        [_text("Deleted.")],
    ]))
    _, headers = _auth(client)
    job = _start(client, headers, "Tidy up Linear")
    assert job["status"] == "waiting_approval" and calls == []
    assert job["agent"]["transcript"][-1]["label"] == "Use Jira and Confluence: delete board"


def test_find_app_tools_with_no_match_says_what_is_connected(client, monkeypatch):
    _connect(monkeypatch, MANY)
    model = FakeModel([[_tool(agent_loop.FIND_APP_TOOLS, {"query": "invoice refund"})], [_text("No.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "Refund the invoice")
    said = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert "No connected-app tool matched" in said and "Linear" in said and "find_app" in said


def test_expired_sign_in_shows_a_reconnect_card(client, monkeypatch):
    _connect(monkeypatch, [MANY[0]])

    def expired(*_a, **_k):
        raise mcp_bridge.McpSignInNeeded("linear")

    monkeypatch.setattr(mcp_bridge, "call", expired)
    model = FakeModel([[_tool("app__linear__list_issue", {})], [_text("Please reconnect Linear.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "List my Linear issues")
    card = next(e for e in job["agent"]["transcript"] if e["type"] == "connect")
    assert card["app"] == "linear" and card["name"] == "Linear" and card["reason"] == "reconnect"
    assert "sign-in has expired" in model.calls[1]["messages"][-1]["content"][0]["content"]


# ---- the bridge itself --------------------------------------------------------------------------------------

class _Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad", request=httpx.Request("GET", "http://x"), response=None)


@pytest.fixture
def bridge(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(mcp_bridge, "settings", SimpleNamespace(saker_billing_api_url="http://code.internal",
                                                                saker_internal_token="t"))
    monkeypatch.setattr(mcp_bridge, "_email", lambda db, user: "sam@example.com")
    monkeypatch.setattr(mcp_bridge.time, "sleep", lambda s: None)
    mcp_bridge._cache.clear()
    mcp_bridge._last_good.clear()
    return monkeypatch


def test_the_apps_own_error_reaches_the_agent(bridge):
    bridge.setattr(mcp_bridge.httpx, "post", lambda *a, **k: _Resp(200, {
        "ok": False, "error": "The tool server reported an error.",
        "result": {"isError": True, "content": [{"type": "text", "text": "teamId is required"}]}}))
    with pytest.raises(mcp_bridge.McpBridgeError, match="Linear said: teamId is required"):
        mcp_bridge.call(None, "sam", "linear", "create_issue", {}, allow_write=True)


def test_expired_sign_in_is_its_own_error(bridge):
    bridge.setattr(mcp_bridge.httpx, "post", lambda *a, **k: _Resp(200, {"ok": False, "error": "401", "auth_required": True}))
    with pytest.raises(mcp_bridge.McpSignInNeeded) as caught:
        mcp_bridge.call(None, "sam", "notion", "search", {}, allow_write=False)
    assert caught.value.server == "notion" and "Notion needs you to sign in again" in str(caught.value)


def test_a_call_that_never_left_is_retried_once_even_for_a_change(bridge):
    tries = []

    def post(*a, **k):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ConnectError("refused")
        return _Resp(200, {"ok": True, "result": {"content": [{"type": "text", "text": "Created LIN-7"}]}})

    bridge.setattr(mcp_bridge.httpx, "post", post)
    out = mcp_bridge.call(None, "sam", "linear", "create_issue", {"title": "x"}, allow_write=True)
    assert len(tries) == 2 and out["text"] == "Created LIN-7"


def test_a_busy_reply_is_retried_for_reads_but_never_for_changes(bridge):
    tries = []
    bridge.setattr(mcp_bridge.httpx, "post", lambda *a, **k: tries.append(1) or _Resp(503, {}))
    with pytest.raises(mcp_bridge.McpBridgeError):
        mcp_bridge.call(None, "sam", "linear", "list_issues", {}, allow_write=False)
    assert len(tries) == 2
    tries.clear()
    with pytest.raises(mcp_bridge.McpBridgeError):
        mcp_bridge.call(None, "sam", "linear", "create_issue", {}, allow_write=True)
    assert len(tries) == 1


def test_a_slow_change_warns_it_may_have_happened(bridge):
    def slow(*a, **k):
        raise httpx.ReadTimeout("slow")

    bridge.setattr(mcp_bridge.httpx, "post", slow)
    with pytest.raises(mcp_bridge.McpBridgeError, match="may still have made the change"):
        mcp_bridge.call(None, "sam", "linear", "create_issue", {}, allow_write=True)


def test_a_brief_outage_keeps_the_last_list_that_worked(bridge):
    listed = {"servers": [{"name": "linear", "tools": []}]}
    bridge.setattr(mcp_bridge.httpx, "get", lambda *a, **k: _Resp(200, listed))
    assert [s["name"] for s in mcp_bridge.servers(None, "sam")] == ["linear"]

    def down(*a, **k):
        raise httpx.ConnectError("down")

    bridge.setattr(mcp_bridge.httpx, "get", down)
    assert [s["name"] for s in mcp_bridge.servers(None, "sam", fresh=True)] == ["linear"]
    mcp_bridge._last_good.clear()
    assert mcp_bridge.servers(None, "sam", fresh=True) == []


def test_results_read_as_text():
    assert mcp_bridge.result_text({"content": [{"type": "text", "text": "Two issues"},
                                               {"type": "image", "data": "x", "mimeType": "image/png"}]}) == \
        "Two issues\n\n[image returned by the app: attached below when it's a picture you can see]"
    assert '"count": 2' in mcp_bridge.result_text({"content": [], "structuredContent": {"count": 2}})
    assert mcp_bridge.result_text({"content": []}) == "The tool ran and returned nothing."
    long = mcp_bridge.result_text({"content": [{"type": "text", "text": "x" * 30_000}]})
    assert len(long) < 20_200 and long.endswith("smaller page)")


def test_app_names_read_well():
    assert mcp_bridge.display_name("notion") == "Notion"
    assert mcp_bridge.display_name("atlassian") == "Jira and Confluence"
    assert mcp_bridge.display_name("my-crm") == "My crm"
    assert mcp_bridge.display_name("HubSpot") == "HubSpot"


def test_a_picture_from_an_app_reaches_the_agent(client, monkeypatch):
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    _connect(monkeypatch, [{"name": "figma", "tools": [{"name": "get_frame", "description": "Get a frame", "read_only": True,
                                                         "inputSchema": {"type": "object", "properties": {}}}]}])
    monkeypatch.setattr(mcp_bridge, "call", lambda db, user, server, tool, args, *, allow_write: {
        "text": "Frame: Home", "image": mcp_bridge.result_image({"content": [{"type": "image", "mimeType": "image/png", "data": png}]})})
    model = FakeModel([[_tool("app__figma__get_frame", {})], [_text("The hero is too tall.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    _start(client, headers, "Review my Figma home frame")
    sent = model.calls[1]["messages"][-1]["content"][0]["content"]
    assert sent[0] == {"type": "text", "text": "Frame: Home"}
    assert sent[1]["type"] == "image" and sent[1]["source"]["media_type"] == "image/png"


def test_only_real_pictures_are_passed_on():
    assert mcp_bridge.result_image({"content": [{"type": "image", "mimeType": "image/svg+xml", "data": "PHN2Zz4="}]}) is None
    assert mcp_bridge.result_image({"content": [{"type": "image", "mimeType": "image/png", "data": "not base64!"}]}) is None
    assert mcp_bridge.result_image({"content": [{"type": "image", "mimeType": "image/png", "data": "x" * 5_000_000}]}) is None
    assert mcp_bridge.result_image({"content": [{"type": "text", "text": "hi"}]}) is None

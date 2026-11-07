from app.auth import get_current_user
from app.main import app
from app.models import AuditLogRecord, PluginInstallation
from app.plugins.builtin import SOURCE_LINKS
from app.tools.tool_manager import execute_tool


def test_plugin_install_invoke_uninstall_and_account_scope(client, registered_user, db_session):
    owner = registered_user["username"]
    app.dependency_overrides[get_current_user] = lambda: owner
    path = "/plugins/source-links"
    tool_id = SOURCE_LINKS["tool_id"]
    supplied = "Read https://example.com/report and https://user:secret@example.com/private"
    try:
        catalog = client.get("/plugins")
        assert catalog.status_code == 200
        assert len(catalog.json()["plugins"]) == 1
        assert catalog.json()["plugins"][0]["enabled"] is False
        assert client.post(path + "/invoke", json={"text": supplied}).status_code == 403
        assert execute_tool(owner, tool_id, supplied)["status"] == "blocked"

        installed = client.put(path + "/installation")
        assert installed.status_code == 200
        assert installed.json()["plugin"]["enabled"] is True
        assert db_session.get(PluginInstallation, (owner, "source-links")).installed_version == "1.0.0"
        result = client.post(path + "/invoke", json={"text": supplied})
        assert result.status_code == 200, result.text
        assert result.json()["output"]["links"] == ["https://example.com/report"]
        assert execute_tool(owner, tool_id, "https://example.org/")["status"] == "success"
        assert execute_tool("other-user", tool_id, supplied)["status"] == "blocked"

        assert client.delete(path + "/installation").status_code == 200
        assert client.get("/plugins").json()["plugins"][0]["enabled"] is False
        assert execute_tool(owner, tool_id, supplied)["status"] == "blocked"
        assert client.post(path + "/invoke", json={"text": supplied}).status_code == 403
        events = db_session.query(AuditLogRecord).filter_by(username=owner).all()
        assert {"plugin.installed", "plugin.tool_invoked", "plugin.uninstalled"} <= {e.event for e in events}
        assert "secret" not in str([e.details for e in events])
    finally:
        app.dependency_overrides.pop(get_current_user, None)

import sys
from pathlib import Path

from app.services.mcp_runner import call_stdio_tool, probe_stdio

FAKE = str(Path(__file__).resolve().parent / "mcp_fake_server.py")
CMD = f'"{sys.executable}" "{FAKE}"'


def test_stdio_probe_lists_tools():
    result = probe_stdio(CMD, timeout=15)
    assert result.status == "connected", result.note
    names = [t["name"] for t in result.tools]
    assert "echo" in names


def test_stdio_call_echo():
    out = call_stdio_tool(CMD, "echo", {"message": "hi"}, timeout=15)
    assert out.get("ok"), out
    text = str(out.get("result"))
    assert "echo:hi" in text

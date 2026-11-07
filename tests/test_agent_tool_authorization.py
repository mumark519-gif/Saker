from types import SimpleNamespace

import pytest

from app.intelligence.own_module import FalconOwnModule
from app.intelligence.planning import ExecutionPlan, PlanStep
from app.tools import tool_manager


@pytest.mark.parametrize("requested", ["web_search", "terminal", "connector.send"])
def test_plan_cannot_expand_agent_tool_permissions(monkeypatch, requested):
    module = FalconOwnModule()
    plan = ExecutionPlan("restricted", "Analyze data", [
        PlanStep("allowed", "Analyze", kind="tool", tool="python"),
        PlanStep("denied", "Unauthorized expansion", kind="tool", tool=requested),
    ], [])
    monkeypatch.setattr(module, "prepare", lambda *args, **kwargs:
                        SimpleNamespace(plan=plan))
    calls = []
    monkeypatch.setattr(tool_manager, "execute_tool", lambda *args, **kwargs: calls.append(args))
    with pytest.raises(PermissionError, match="configured permissions"):
        module.run("Analyze data", username="owner", allowed_tools=("python",),
                   context={"available_skills": [{"tools": [requested]}], "approved": True})
    assert calls == []

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.agents.orchestrator import orchestrate
from app.api.chat import ChatRequest
from app.services.chat_service import _run_orchestration, chat_stream


def test_chat_request_work_controls_are_optional_and_allowlisted():
    default_request = ChatRequest(chat_id=1, message="Hello")

    assert default_request.mode == "chat"
    assert default_request.web_enabled is False
    assert default_request.actions == []

    work_request = ChatRequest(
        chat_id=1,
        message="Create a sourced brief",
        mode="work",
        web_enabled=True,
        actions=["Research", "Analyze", "Create"],
    )

    assert work_request.mode == "work"
    assert work_request.web_enabled is True
    assert work_request.actions == ["Research", "Analyze", "Create"]

    with pytest.raises(ValidationError):
        ChatRequest(chat_id=1, message="Hello", mode="autonomous")

    with pytest.raises(ValidationError):
        ChatRequest(chat_id=1, message="Hello", actions=["Delete files"])


def test_chat_service_threads_work_controls_to_orchestrator():
    request = SimpleNamespace(
        message="Create a sourced brief",
        mode="work",
        web_enabled=True,
        actions=["Research", "Create"],
    )

    with patch(
        "app.services.chat_service.orchestrate",
        return_value={"synthesis_prompt": "ready"},
    ) as mocked_orchestrate:
        result = _run_orchestration(
            prompt="prepared prompt",
            current_user="falcon-user",
            db=object(),
            request=request,
        )

    assert result == {
        "synthesis_prompt": (
            "prepared prompt\n\n"
            "FALCON ORCHESTRATION RESULTS:\n"
            "ready"
        )
    }
    mocked_orchestrate.assert_called_once_with(
        db=mocked_orchestrate.call_args.kwargs["db"],
        username="falcon-user",
        question="Create a sourced brief",
        mode="work",
        web_enabled=True,
        actions=["Research", "Create"],
    )


def test_chat_service_automatically_enables_web_for_current_requests():
    request = SimpleNamespace(
        message="What is the latest Falcon market news today?",
        mode="chat",
        web_enabled=False,
        actions=[],
    )

    with patch("app.services.chat_service.orchestrate", return_value={}) as mocked_orchestrate:
        _run_orchestration("prepared prompt", "falcon-user", object(), request)

    assert mocked_orchestrate.call_args.kwargs["web_enabled"] is True


def test_chat_service_never_overrides_an_explicit_no_web_request():
    request = SimpleNamespace(
        message="Explain today's market without searching the web",
        mode="chat",
        web_enabled=False,
        actions=[],
    )

    with patch("app.services.chat_service.orchestrate", return_value={}) as mocked_orchestrate:
        _run_orchestration("prepared prompt", "falcon-user", object(), request)

    assert mocked_orchestrate.call_args.kwargs["web_enabled"] is False


@pytest.mark.parametrize(
    ("web_enabled", "actions"),
    [
        (True, []),
        (False, ["Research", "Create"]),
    ],
)
def test_orchestrator_forces_web_and_preserves_work_context(
    web_enabled,
    actions,
):
    adaptive_result = {
        "status": "completed",
        "successful": True,
        "rounds": 1,
        "history": [],
        "recovery": {},
        "verification": {"verified": True},
        "final_plan": {"steps": []},
        "result": {
            "status": "completed",
            "successful": True,
            "completed_steps": 1,
            "failed_steps": 0,
            "total_steps": 1,
            "tools": {"web_search": [{"title": "Source"}]},
            "agents": {},
            "context_snapshot": {},
        },
    }

    with (
        patch(
            "app.agents.orchestrator.create_plan",
            return_value={"steps": []},
        ),
        patch(
            "app.agents.orchestrator.execute_workflow",
            return_value=[],
        ),
        patch(
            "app.agents.orchestrator.reason_about_plan",
            return_value={},
        ),
        patch(
            "app.agents.orchestrator.decide_tool_usage",
            return_value={"steps": []},
        ),
        patch(
            "app.agents.orchestrator.should_use_web",
            return_value=False,
        ),
        patch(
            "app.agents.orchestrator.should_use_documents",
            return_value=False,
        ),
        patch(
            "app.agents.orchestrator.memory_provider.search",
            return_value=[],
        ),
        patch(
            "app.agents.orchestrator.execute_adaptively",
            return_value=adaptive_result,
        ) as mocked_adaptive,
        patch(
            "app.agents.orchestrator.build_research_context",
            return_value="grounded research",
        ),
        patch(
            "app.agents.orchestrator.collaborate",
            return_value={},
        ),
        patch(
            "app.agents.orchestrator.synthesize_collaboration",
            return_value="",
        ),
        patch(
            "app.agents.orchestrator.reflect",
            return_value="",
        ),
    ):
        result = orchestrate(
            db=object(),
            username="falcon-user",
            question="Build a market brief",
            mode="work",
            web_enabled=web_enabled,
            actions=actions,
        )

    assert result["use_web"] is True
    assert result["request_context"] == {
        "mode": "work",
        "web_enabled": web_enabled,
        "actions": actions,
        "source_policy": "auto",
    }
    assert result["execution"]["request_context"] == result["request_context"]
    assert result["plan"]["steps"][0] == {
        "type": "tool",
        "tool": "web_search",
        "input": "Build a market brief",
    }
    assert "REQUEST CONTEXT" in result["synthesis_prompt"]
    assert "'mode': 'work'" in result["synthesis_prompt"]
    assert f"'actions': {actions!r}" in result["synthesis_prompt"]
    assert mocked_adaptive.call_args.kwargs["use_web"] is True


def test_streaming_plan_limit_message_survives_lazy_iteration():
    request = SimpleNamespace(
        chat_id=1,
        message="Hello",
        incognito=False,
    )

    with (
        patch("app.services.chat_service.ensure_personal_organization"),
        patch(
            "app.services.chat_service.enforce_plan_limit",
            side_effect=PermissionError("Monthly chat limit reached."),
        ),
    ):
        stream = chat_stream(request, "falcon-user", object())

    assert list(stream) == ["Monthly chat limit reached."]

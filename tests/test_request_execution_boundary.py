"""All durable request paths share the worker-only production boundary."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from billing_support import paid_auth as _auth
from fastapi import BackgroundTasks
from test_agent_definitions import _agent_payload

from app.api import finance
from app.core.settings import inline_requests_allowed, settings
from app.finance import dispatch
from app.models import AgentTask, WorkJob


@pytest.mark.parametrize("environment", ["development", "production"])
@pytest.mark.parametrize("kind", ["task", "agent", "finance", "chat_finance"])
def test_durable_requests_queue_even_with_inline_flag_enabled(
    client,
    monkeypatch,
    db_session,
    environment,
    kind,
):
    def forbidden(*args, **kwargs):
        pytest.fail("Durable execution must not run inside the HTTP process")

    for module in (finance,):
        monkeypatch.setattr(
            module,
            "settings",
            replace(
                settings,
                env=environment,
                inline_task_execution=True,
            ),
        )
    from app.services import task_service

    monkeypatch.setattr(task_service, "run_task", forbidden)
    username, headers = _auth(client)
    if kind == "task":
        created = client.post(
            "/tasks",
            headers=headers,
            json={
                "goal": "Prepare a research summary",
                "approval_required": True,
            },
        )
        assert created.status_code == 200, created.text
        assert created.json()["status"] == "awaiting_approval"
        response = client.post(f"/tasks/{created.json()['id']}/approve", headers=headers)
    elif kind == "agent":
        created = client.post("/agents/definitions", headers=headers, json=_agent_payload(approval_required=False))
        assert created.status_code == 201, created.text
        response = client.post(
            f"/agents/definitions/{created.json()['id']}/runs", headers=headers, json={"goal": "Research a supplier"}
        )
    elif kind == "finance":
        response = client.post("/finance/runs", headers=headers, json={"primary_symbol": "NVDA"})
    else:
        background = BackgroundTasks()
        result = dispatch.dispatch_finance_intent(
            db_session,
            username,
            "Analyze NVDA",
            dispatch.FinanceIntent(primary_symbol="NVDA"),
            background_tasks=background,
        )
        assert background.tasks == []
        assert result["status"] == "queued"
        response = None
    if response is not None:
        assert response.status_code in {200, 201}, response.text
        assert response.json()["status"] == "queued"
    persisted = db_session.query(WorkJob).filter_by(username=username).all()
    assert len(persisted) == 1
    assert persisted[0].status == "pending"
    assert persisted[0].started_at is None
    assert persisted[0].result_json is None
    assert db_session.query(AgentTask).count() == 0


@pytest.mark.parametrize(
    "environment,enabled,allowed",
    [
        ("testing", True, True),
        ("testing", False, False),
        ("production", True, False),
        ("development", True, False),
        ("unknown", True, False),
    ],
)
def test_shared_inline_policy(environment, enabled, allowed):
    assert (
        inline_requests_allowed(
            SimpleNamespace(
                env=environment,
                inline_task_execution=enabled,
            )
        )
        is allowed
    )


def test_incomplete_configuration_cannot_enable_request_execution():
    assert not inline_requests_allowed(SimpleNamespace(inline_task_execution=True))

"""GitHub Decisions cannot fall back to a mutable connection destination."""
from types import SimpleNamespace

import pytest

from app.services import work_core


@pytest.mark.parametrize("provider_result", [{}, {"full_name": "invalid"}, {"repository": "../other/repo"}])
def test_github_binding_requires_observed_exact_repository(monkeypatch, provider_result):
    observed = SimpleNamespace(position=0, capability="github", status="completed",
                               result_json={"provider_result": provider_result})
    monkeypatch.setattr(work_core, "_steps", lambda *args: [observed])
    step = SimpleNamespace(kind="action", input_json={}, position=1)
    job = SimpleNamespace(goal='Create a GitHub issue titled "Broken login"')
    with pytest.raises(NotImplementedError, match="exact repository"):
        work_core._bind_github_action(None, job, step)
    assert step.input_json == {}

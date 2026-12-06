from app.enterprise.billing.service import feature_allowed
from app.enterprise.billing.shared import PLAN_MAP
from app.services.work_usage import TASK_ALLOWANCE


def test_trial_runs_a_few_tasks_and_an_ended_trial_runs_none():
    assert PLAN_MAP["trial"] == "trial" and PLAN_MAP["free"] == "free"
    assert TASK_ALLOWANCE["trial"] == 5 and TASK_ALLOWANCE["free"] == 0
    assert feature_allowed("trial", "work") is True
    assert feature_allowed("free", "work") is False

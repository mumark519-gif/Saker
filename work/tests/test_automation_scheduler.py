from datetime import datetime, timedelta, timezone

import pytest

from app.models import Automation, ScheduledTask
from scripts import scheduler
from scripts.scheduler import next_run


def test_next_run_legacy_daily_utc_schedule():
    after = datetime(2026, 8, 26, 8, 30, tzinfo=timezone.utc)
    assert next_run("0 9 * * *", after) == datetime(2026, 8, 26, 9, 0, tzinfo=timezone.utc)


def test_next_run_weekday():
    after = datetime(2026, 8, 28, 9, 1, tzinfo=timezone.utc)  # Friday
    assert next_run("0 9 * * 0-4", after).weekday() == 0  # next Monday


def test_legacy_schedule_requires_both_day_and_monday_based_weekday():
    # Existing saved schedules must not silently change to standard cron's OR rule.
    after = datetime(2026, 8, 1, tzinfo=timezone.utc)
    assert next_run("0 9 1 * 0", after) == datetime(2027, 2, 1, 9, tzinfo=timezone.utc)


@pytest.mark.parametrize("offset_hours", [-7, 5])
def test_legacy_schedule_normalizes_observation_time_not_schedule_timezone(offset_hours):
    observed = datetime(2026, 8, 26, 8, 30, tzinfo=timezone.utc)
    local_observation = observed.astimezone(timezone(timedelta(hours=offset_hours)))
    assert next_run("0 9 * * *", local_observation) == datetime(2026, 8, 26, 9, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "expression",
    ["*/0 * * * *", "60 * * * *", "0 9 31 2 *", "0 9 5-1 * *", "0-999999999999 * * * *", "* 0-999999999999 * * *"],
)
def test_invalid_or_impossible_schedule_fails_without_unbounded_search(expression):
    with pytest.raises(ValueError):
        next_run(expression, datetime(2026, 9, 28, tzinfo=timezone.utc))


def test_scheduler_handles_sqlite_naive_times_and_does_not_enqueue_twice(client, db_session, monkeypatch):
    from billing_support import paid_auth

    username, _ = paid_auth(client)
    now = datetime(2026, 9, 6, 12, tzinfo=timezone.utc)
    calls = []
    original_admit = scheduler.task_work.admit

    def admit(*args, **kwargs):
        calls.append(args)
        return original_admit(*args, **kwargs)

    monkeypatch.setattr(scheduler.task_work, "admit", admit)
    db_session.add_all(
        [
            ScheduledTask(
                id="scheduled",
                username=username,
                goal="Run report",
                cron="*/15 * * * *",
                next_run_at=now.replace(tzinfo=None),
            ),
            Automation(
                id="automatic",
                username=username,
                name="Report",
                instruction="Run report",
                schedule="*/15 * * * *",
                approved=1,
                next_run_at=now.replace(tzinfo=None),
            ),
        ]
    )
    db_session.commit()
    assert scheduler.run_scheduler_cycle(db_session, now) == []
    assert len(calls) == 2
    assert scheduler.run_scheduler_cycle(db_session, now) == []
    assert len(calls) == 2


def test_invalid_schedule_disables_without_execution(db_session, monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler.task_work, "admit", lambda *args, **kwargs: calls.append(args))
    row = ScheduledTask(id="invalid", username="scheduler-test", goal="Do not run", cron="invalid")
    db_session.add(row)
    db_session.commit()
    scheduler.run_scheduler_cycle(db_session)
    assert not calls
    assert row.enabled == 0


def test_scheduled_tasks_use_standard_cron_weekdays_and_local_time():
    monday_utc_midnight = datetime(2026, 12, 7, tzinfo=timezone.utc)
    every_monday = next_run("0 9 * * 1", monday_utc_midnight, standard=True)
    assert every_monday.strftime("%A %H:%M") == "Monday 09:00"
    assert next_run("0 9 * * 1-5", datetime(2026, 12, 11, 10, tzinfo=timezone.utc), standard=True).strftime("%A") == "Monday"
    assert next_run("0 9 * * 7", monday_utc_midnight, standard=True).strftime("%A") == "Sunday"
    # 9:00 in Pakistan is 04:00 UTC
    assert next_run("0 9 * * 1", monday_utc_midnight, "Asia/Karachi", standard=True) == datetime(2026, 12, 7, 4, tzinfo=timezone.utc)

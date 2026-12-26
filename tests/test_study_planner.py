"""Tests for the study planning engine."""
from __future__ import annotations

from datetime import date, timedelta

from app.models.task import BAGRUT_TYPE
from app.services.study_planner import build_study_plan
from app.utils.config_manager import Settings
from tests.test_workload_calculator import TODAY, make_task


def sessions_of(plan, key):
    return [s for p in plan.days for s in p.sessions if s.task_key == key]


def test_never_schedules_after_deadline_and_completes_work():
    s = Settings()
    t = make_task(total=12, deadline=TODAY + timedelta(days=4))
    plan = build_study_plan([t], s, TODAY)
    ss = sessions_of(plan, t.key)
    assert ss and all(x.day <= t.deadline for x in ss)
    assert sum(x.exercises for x in ss) == 12
    assert not plan.unscheduled


def test_exam_not_scheduled_on_exam_day():
    s = Settings()
    t = make_task(ttype="מבחן", total=1, deadline=TODAY + timedelta(days=3))
    plan = build_study_plan([t], s, TODAY)
    ss = sessions_of(plan, t.key)
    assert ss and max(x.day for x in ss) < t.deadline
    assert all(x.exercises is None for x in ss)          # whole-task work, not "1 exercise"
    assert sum(x.minutes for x in ss) >= s.exam_prep_minutes


def test_work_is_spread_not_crammed_on_one_day():
    s = Settings()
    t = make_task(total=10, deadline=TODAY + timedelta(days=4))
    plan = build_study_plan([t], s, TODAY)
    days_used = {x.day for x in sessions_of(plan, t.key)}
    assert len(days_used) >= 4


def test_daily_capacity_respected():
    s = Settings()
    tasks = [make_task(row=i, subject=f"מקצוע{i}", total=30, deadline=TODAY + timedelta(days=3)) for i in range(2, 5)]
    plan = build_study_plan(tasks, s, TODAY)
    for p in plan.days:
        assert p.planned_minutes <= p.capacity_minutes


def test_overload_reported_never_hidden():
    s = Settings()
    t = make_task(total=100, deadline=TODAY + timedelta(days=1))   # 2000 min, ~360 available
    plan = build_study_plan([t], s, TODAY)
    assert plan.unscheduled and plan.unscheduled[0].task_key == t.key
    assert plan.unscheduled[0].minutes > 0
    assert plan.warnings
    placed = sum(x.minutes for x in sessions_of(plan, t.key))
    assert placed + plan.unscheduled[0].minutes >= 2000 - 20


def test_overdue_unfinished_is_listed_not_scheduled():
    s = Settings()
    t = make_task(total=5, deadline=TODAY - timedelta(days=2))
    plan = build_study_plan([t], s, TODAY)
    assert not sessions_of(plan, t.key)
    assert plan.unscheduled[0].reason.startswith("המועד חלף")


def test_submitted_and_complete_tasks_not_planned():
    s = Settings()
    done = make_task(row=2, total=5, done=5)
    sub = make_task(row=3, total=5, submitted=True)
    plan = build_study_plan([done, sub], s, TODAY)
    assert all(not p.sessions for p in plan.days)
    assert any("טרם סומנה כהוגשה" in w for w in plan.warnings)


def test_urgent_task_gets_work_first_when_tight():
    s = Settings()
    s.study_sunday_minutes = 60
    s.study_monday_minutes = 60
    urgent = make_task(row=2, subject="דחוף", total=6, deadline=TODAY + timedelta(days=1))
    later = make_task(row=3, subject="מאוחר", total=6, deadline=TODAY + timedelta(days=10))
    plan = build_study_plan([later, urgent], s, TODAY)
    first = plan.days[0].sessions
    assert first and first[0].subject == "דחוף"
    assert sum(x.exercises for x in sessions_of(plan, urgent.key)) == 6


def test_recalculates_when_progress_changes():
    s = Settings()
    before = make_task(total=10, done=0, deadline=TODAY + timedelta(days=4))
    after = make_task(total=10, done=6, deadline=TODAY + timedelta(days=4))
    a = sum(x.exercises for x in sessions_of(build_study_plan([before], s, TODAY), before.key))
    b = sum(x.exercises for x in sessions_of(build_study_plan([after], s, TODAY), after.key))
    assert (a, b) == (10, 4)


def test_difficulty_multiplier_increases_time():
    s = Settings()
    easy = make_task(total=4, difficulty="קל", deadline=TODAY + timedelta(days=2))
    hard = make_task(total=4, difficulty="קשה", deadline=TODAY + timedelta(days=2))
    e = sum(x.minutes for x in sessions_of(build_study_plan([easy], s, TODAY), easy.key))
    h = sum(x.minutes for x in sessions_of(build_study_plan([hard], s, TODAY), hard.key))
    assert h == int(e * 1.5)


def test_future_days_present_even_without_tasks():
    plan = build_study_plan([], Settings(), TODAY)
    assert len(plan.days) == 14 and plan.days[0].day == TODAY


def test_daily_plan_capacities_come_from_per_weekday_settings():
    settings = Settings(
        study_sunday_minutes=31,
        study_monday_minutes=32,
        study_tuesday_minutes=33,
        study_wednesday_minutes=34,
        study_thursday_minutes=35,
        study_friday_minutes=36,
        study_saturday_minutes=37,
    )
    plan = build_study_plan([], settings, TODAY)
    assert [day.capacity_minutes for day in plan.days[:7]] == list(range(31, 38))


def test_bagrut_prep_time_is_scheduled_before_deadline():
    settings = Settings(bagrut_prep_minutes=90)
    task = make_task(ttype=BAGRUT_TYPE, total=0, deadline=TODAY + timedelta(days=2))

    plan = build_study_plan([task], settings, TODAY)
    sessions = sessions_of(plan, task.key)

    assert sessions
    assert sum(session.minutes for session in sessions) == 90
    assert all(session.day < task.deadline for session in sessions)


def test_tight_deadline_respects_per_day_study_capacity():
    s = Settings()
    s.study_sunday_minutes = 120
    s.study_monday_minutes = 120
    s.study_tuesday_minutes = 120
    sunday = date(2026, 12, 20)
    t = make_task(total=24, deadline=sunday + timedelta(days=2))
    plan = build_study_plan([t], s, sunday)
    assert not plan.unscheduled or plan.unscheduled[0].minutes < 480
    assert sum(x.minutes for x in sessions_of(plan, t.key)) >= 480 - 20 or plan.unscheduled


def test_plan_only_includes_tasks_schedulable_within_14_days():
    within = make_task(row=2, total=2, deadline=TODAY + timedelta(days=13))
    outside = make_task(row=3, total=2, deadline=TODAY + timedelta(days=14))
    plan = build_study_plan([within, outside], Settings(), TODAY)
    assert len(plan.days) == 14
    assert all(session.day <= TODAY + timedelta(days=13)
               for day in plan.days for session in day.sessions)
    assert sessions_of(plan, within.key)
    assert not sessions_of(plan, outside.key)

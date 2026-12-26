"""Tests for effort estimation and capacity calculations."""
from __future__ import annotations

from datetime import date, time, timedelta

from app.models.task import BAGRUT_TYPE, MOCHENET_TYPE, Task
from app.models.timetable import weekday_index
from app.services import workload_calculator as wc
from app.services.excel_repository import ExcelRepository
from app.services.timetable_service import parse_timetable
from app.utils.config_manager import Settings

TODAY = date(2026, 12, 20)  # Sunday


def make_task(row=2, subject="מתמטיקה", ttype="עבודה", total=10, done=0, difficulty="קל",
              deadline=TODAY + timedelta(days=5), submitted=False, priority="בינונית", title="תרגילים"):
    return Task(row=row, number=row, subject=subject, task_type=ttype, title=title, notes="",
                difficulty=difficulty, assigned_date=None, deadline=deadline,
                total_exercises=total, completed_exercises=done, submitted=submitted, priority=priority)


def test_weekday_index():
    assert weekday_index(date(2026, 12, 20)) == 0   # Sunday
    assert weekday_index(date(2026, 12, 25)) == 5   # Friday
    assert weekday_index(date(2026, 12, 26)) == 6   # Saturday


def test_estimate_uses_remaining_and_multiplier():
    s = Settings()
    assert wc.estimate_remaining_minutes(make_task(total=10, done=4, difficulty="קל"), s) == 6 * 20
    assert wc.estimate_remaining_minutes(make_task(total=10, done=0, difficulty="בינוני"), s) == 250
    assert wc.estimate_remaining_minutes(make_task(total=10, done=0, difficulty="קשה"), s) == 300
    assert wc.estimate_remaining_minutes(make_task(total=10, done=10), s) == 0


def test_exam_with_one_exercise_uses_prep_time_not_one_minute():
    s = Settings()
    exam = make_task(ttype="מבחן", total=1, done=0, difficulty="בינוני")
    assert wc.estimate_remaining_minutes(exam, s) == int(s.exam_prep_minutes * 1.25)
    assert wc.estimate_remaining_minutes(make_task(ttype="מבחן", total=1, done=1), s) == 0
    s.exam_prep_minutes = 90
    assert wc.estimate_remaining_minutes(make_task(ttype="מבחן", total=1, difficulty="קל"), s) == 90


def test_exam_with_many_exercises_uses_exercise_count():
    s = Settings()
    exam = make_task(ttype="מבחן", total=10, done=5, difficulty="קל")
    assert wc.estimate_remaining_minutes(exam, s) == 100


def test_mochenet_uses_exam_prep_rules():
    settings = Settings(exam_prep_minutes=150)
    task = make_task(ttype=MOCHENET_TYPE, total=1, difficulty="בינוני")
    assert task.is_exam and not task.is_bagrut
    assert wc.is_whole_task(task, settings)
    assert wc.estimate_remaining_minutes(task, settings) == 188


def test_bagrut_uses_its_own_prep_setting_even_without_exercise_count():
    s = Settings(bagrut_prep_minutes=180)
    bagrut = make_task(ttype=BAGRUT_TYPE, total=0, difficulty="בינוני")
    assert bagrut.is_exam and bagrut.is_bagrut
    assert wc.is_whole_task(bagrut, s)
    assert wc.estimate_remaining_minutes(bagrut, s) == 225


def test_single_item_task_uses_single_task_minutes():
    s = Settings()
    assert wc.estimate_remaining_minutes(make_task(total=1, done=0, difficulty="קל"), s) == s.single_task_minutes


def test_last_schedulable_day():
    exam = make_task(ttype="מבחן", deadline=TODAY + timedelta(days=3))
    work = make_task(deadline=TODAY + timedelta(days=3))
    assert wc.last_schedulable_day(exam, TODAY) == TODAY + timedelta(days=2)
    assert wc.last_schedulable_day(work, TODAY) == TODAY + timedelta(days=3)
    assert wc.last_schedulable_day(make_task(deadline=TODAY - timedelta(days=1)), TODAY) is None
    assert wc.last_schedulable_day(make_task(ttype="מבחן", deadline=TODAY), TODAY) == TODAY


def test_study_minutes_are_configured_per_weekday():
    settings = Settings(
        study_sunday_minutes=101,
        study_monday_minutes=102,
        study_tuesday_minutes=103,
        study_wednesday_minutes=104,
        study_thursday_minutes=105,
        study_friday_minutes=106,
        study_saturday_minutes=107,
    )
    dates = [date(2026, 12, 20) + timedelta(days=i) for i in range(7)]
    assert [wc.study_minutes_for_day(day, settings) for day in dates] == list(range(101, 108))


def test_study_time_setting_does_not_depend_on_timetable(workbook_copy):
    tt = parse_timetable(ExcelRepository(workbook_copy).read_sheet_rows("מערכת"))
    assert tt.last_activity_end(0) == time(17, 30)   # Sunday ends 17:30
    assert tt.last_activity_end(1) == time(15, 15)   # Monday 14:30-15:15 is the last lesson
    settings = Settings(study_sunday_minutes=150, study_monday_minutes=75)
    assert wc.study_minutes_for_day(TODAY, settings) == 150
    assert wc.study_minutes_for_day(TODAY + timedelta(days=1), settings) == 75


def test_daily_demand_spreads_evenly_and_skips_submitted():
    s = Settings()
    t = make_task(total=10, deadline=TODAY + timedelta(days=3))       # 200 min over 4 days
    sub = make_task(row=3, submitted=True)
    d = wc.daily_demand([t, sub], s, TODAY)
    assert len(d) == 4 and all(abs(v - 50) < 1e-9 for v in d.values())


def test_minutes_by_subject_and_week():
    s = Settings()
    tasks = [make_task(subject="א", total=3), make_task(row=3, subject="ב", total=2),
             make_task(row=4, subject="א", total=1, submitted=True)]
    assert wc.minutes_by_subject(tasks, s) == {"א": 60, "ב": 40}
    weeks = wc.minutes_by_week({TODAY: 30, TODAY + timedelta(days=1): 30, TODAY + timedelta(days=8): 10})
    assert weeks == {TODAY: 60, TODAY + timedelta(days=7): 10}

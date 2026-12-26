"""Tests for TaskService, statistics, filters and calendar events."""
from __future__ import annotations

from datetime import date, timedelta

from app.gui import theme
from app.models.task import BAGRUT_TYPE, MOCHENET_TYPE
from app.services.excel_repository import ExcelRepository, TaskUpdate
from app.services.task_service import EventKind, TaskFilter, TaskService, calendar_event_for
from app.utils.config_manager import Settings
from tests.test_workload_calculator import make_task

TODAY = date(2026, 12, 15)


def service(path):
    svc = TaskService(ExcelRepository(path), Settings())
    svc.refresh()
    return svc


def test_deadline_calculations():
    t = make_task(deadline=TODAY + timedelta(days=3))
    assert t.days_left(TODAY) == 3
    assert make_task(deadline=TODAY - timedelta(days=1)).days_left(TODAY) == -1
    assert make_task(deadline=None).days_left(TODAY) is None


def test_overdue_rules():
    assert make_task(deadline=TODAY - timedelta(days=1)).is_overdue(TODAY)
    assert not make_task(deadline=TODAY).is_overdue(TODAY)
    assert not make_task(deadline=TODAY - timedelta(days=1), submitted=True).is_overdue(TODAY)


def test_calendar_event_kinds():
    k = lambda **kw: calendar_event_for(make_task(**kw), TODAY).kind
    assert k(ttype="מבחן", deadline=TODAY + timedelta(days=2)) == EventKind.EXAM
    assert k(ttype=BAGRUT_TYPE, deadline=TODAY + timedelta(days=2)) == EventKind.BAGRUT
    assert theme.EVENT_COLORS[EventKind.BAGRUT.value] == "#7E57C2"
    assert k(ttype=MOCHENET_TYPE, deadline=TODAY + timedelta(days=2)) == EventKind.MOCHENET
    assert theme.EVENT_COLORS[EventKind.MOCHENET.value] == "#00897B"
    assert k(deadline=TODAY + timedelta(days=2)) == EventKind.ASSIGNMENT
    assert k(deadline=TODAY - timedelta(days=2)) == EventKind.OVERDUE
    assert k(deadline=TODAY - timedelta(days=2), submitted=True) == EventKind.SUBMITTED
    assert calendar_event_for(make_task(deadline=None), TODAY) is None


def test_bagrut_is_offered_as_a_task_type():
    svc = TaskService(ExcelRepository("unused.xlsx"), Settings())
    assert BAGRUT_TYPE in svc.task_types()
    assert MOCHENET_TYPE in svc.task_types()


def test_real_workbook_stats_and_events(workbook_copy):
    svc = service(workbook_copy)
    st = svc.stats(TODAY)
    assert st.submitted == 11
    assert st.total_active == 11
    assert st.overdue == 2                 # exams on 12/13 and 12/14 are not submitted
    assert st.upcoming_exams == 4 and len(st.nearest) == 5
    assert st.remaining_minutes > 0
    ev = svc.calendar_events(TODAY)
    assert len(ev) == 22 and ev == sorted(ev, key=lambda e: (e.day, e.label))
    assert {e.kind for e in ev} >= {EventKind.SUBMITTED, EventKind.EXAM, EventKind.ASSIGNMENT}


def test_filters(workbook_copy):
    svc = service(workbook_copy)
    assert all(t.subject == "פיזיקה" for t in svc.filtered(TaskFilter(subject="פיזיקה")))
    exams = svc.filtered(TaskFilter(task_type="מבחן"))
    assert len(exams) == 6 and exams == sorted(exams, key=lambda t: t.deadline)
    assert all(not t.submitted for t in svc.filtered(TaskFilter(submitted=False)))
    ranged = svc.filtered(TaskFilter(deadline_from=date(2026, 12, 20), deadline_to=date(2026, 12, 31)))
    assert ranged and all(date(2026, 12, 20) <= t.deadline <= date(2026, 12, 31) for t in ranged)


def test_save_updates_stats_and_plan(workbook_copy):
    svc = service(workbook_copy)
    before = svc.stats(TODAY)
    svc.save_changes([TaskUpdate("R16", completed=3), TaskUpdate("R16", submitted=True)])
    after = svc.stats(TODAY)
    assert after.submitted == before.submitted + 1
    assert after.remaining_minutes < before.remaining_minutes
    assert svc.get("R16").completed_exercises == 3
    plan = svc.study_plan(TODAY)
    assert all(s.task_key != "R16" for p in plan.days for s in p.sessions)


def test_timetable_loaded(workbook_copy):
    svc = service(workbook_copy)
    assert len(svc.timetable.slots) >= 10
    assert svc.timetable.last_activity_end(4) is not None

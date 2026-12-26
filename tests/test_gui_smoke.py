"""Offscreen GUI smoke tests against a temporary workbook copy."""
from __future__ import annotations

import os
from datetime import date, time, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.gui.app_context import AppContext  # noqa: E402
from app.gui.bidi import hebrew  # noqa: E402
from app.gui.calendar_view import shift_anchor, visible_days  # noqa: E402
from app.gui.dashboard import free_periods_in_next_week, next_school_year_end  # noqa: E402
from app.gui.dashboard import DashboardView  # noqa: E402
from app.gui.main_window import MainWindow  # noqa: E402
from app.gui.tasks_view import NewTaskDialog  # noqa: E402
from app.models.task import BAGRUT_TYPE, Task  # noqa: E402
from app.models.timetable import TimeSlot, Timetable, TimetableCell  # noqa: E402
from app.services.excel_repository import TaskUpdate  # noqa: E402
from app.utils.config_manager import ConfigManager  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ctx(qapp, workbook_copy, tmp_path):
    c = AppContext(ConfigManager(tmp_path / "cfg"))
    c.settings.excel_path = str(workbook_copy)
    c.settings.backup_dir = str(tmp_path / "bak")
    c.today_override = date(2026, 1, 5)
    assert c.reload()
    return c


def test_all_views_build_and_save_refreshes(ctx):
    win = MainWindow(ctx)
    assert win.stack.count() == 7
    task = next(t for t in ctx.service.tasks if not t.submitted and t.total_exercises > t.completed_exercises)
    new = task.completed_exercises + 1
    assert ctx.save_updates([TaskUpdate(task.key, new, task.submitted)])
    assert ctx.service.get(task.key).completed_exercises == new
    for v in win.views.values():
        v.refresh() if hasattr(v, "refresh") else None


def test_new_task_deadline_is_editable_by_default(ctx):
    dialog = NewTaskDialog(ctx)
    assert dialog.deadline_enabled.isChecked()
    assert dialog.deadline.isEnabled()
    assert dialog.task_type.findText("בגרות") >= 0
    assert dialog.task_type.findText("מתכונת") >= 0


def test_visible_days_and_shift():
    d = date(2026, 3, 11)
    assert len(visible_days(d, "week")) == 7
    assert len(visible_days(d, "month")) % 7 == 0
    assert shift_anchor(d, "week", 1) > d
    assert shift_anchor(d, "month", -1) < d


def test_dashboard_counts_only_unused_timetable_free_periods():
    today = date(2026, 12, 27)
    timetable = Timetable(
        slots=[TimeSlot("window", time(10), time(11)), TimeSlot("activity", time(11), time(12))],
        cells=[
            [TimetableCell("free") for _ in range(5)],
            [TimetableCell(kind) for kind in ("free", "study", "free", "band", "free")],
        ],
    )
    assert free_periods_in_next_week(timetable, today) == 8
    assert next_school_year_end(date(2026, 6, 1)) == date(2026, 6, 30)
    assert next_school_year_end(date(2026, 7, 1)) == date(2027, 6, 30)


def test_dashboard_shows_bagrut_count_and_14_day_list(ctx):
    dashboard = DashboardView(ctx)
    ctx.service.tasks = []
    dashboard.refresh()
    assert dashboard.bagrut_box.itemAt(0).widget().text() == "אין בגרויות להצגה"

    task = Task(
        row=9001, number=1, subject="מתמטיקה", task_type=BAGRUT_TYPE,
        title="בגרות", notes="", difficulty="בינוני", assigned_date=None,
        deadline=ctx.today() + timedelta(days=5), total_exercises=0,
        completed_exercises=0, submitted=False, priority="גבוהה",
    )
    outside_window = Task(
        row=9002, number=2, subject="מתמטיקה", task_type=BAGRUT_TYPE,
        title="בגרות מאוחרת", notes="", difficulty="בינוני", assigned_date=None,
        deadline=ctx.today() + timedelta(days=15), total_exercises=0,
        completed_exercises=0, submitted=False, priority="גבוהה",
    )
    ctx.service.tasks = [task, outside_window]
    dashboard.refresh()

    assert dashboard.cards["bagrut"].value.text() == "1"
    assert dashboard.bagrut_box.count() == 1


def test_hebrew_helper_matches_matplotlib_capability():
    from app.gui import bidi
    assert hebrew("abc") == "abc"
    if bidi.NATIVE_BIDI:
        assert hebrew("שלום") == "שלום"
    else:
        assert hebrew("שלום") == "םולש"

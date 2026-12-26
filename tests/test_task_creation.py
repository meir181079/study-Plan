from __future__ import annotations

from datetime import date

import openpyxl

from app.services.excel_repository import ExcelRepository, NewTask, TASKS_SHEET
from app.services.task_service import EventKind, calendar_event_for


def _new_workbook(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = TASKS_SHEET
    ws.append([
        "#", "מקצוע", "סוג משימה", "משימה", "הערות", "רמת קושי",
        "תאריך קבלת המשימה", "יעד", 'סה"כ תרגילים', "בוצעו תרגילים",
        "ימים ליעד", "התקדמות", "הוגש?", "עדיפות",
    ])
    ws.append([
        1, "מתמטיקה", "תרגיל", "פתרון", "", "בינוני", date(2026, 1, 1),
        date(2026, 1, 10), 5, 1, "=H2-TODAY()", "=IFERROR(J2/I2,0)", "לא", "בינונית",
    ])
    ws["G2"].number_format = "dd/mm/yyyy"
    ws["H2"].number_format = "dd/mm/yyyy"
    wb.create_sheet("מערכת")
    wb.create_sheet("מפת הבגרויות")
    wb.save(path)


def test_add_task_appends_to_workbook_and_preserves_calculated_columns(tmp_path):
    path = tmp_path / "planner.xlsx"
    _new_workbook(path)
    repo = ExcelRepository(path)
    repo.load_tasks()

    result = repo.add_task(NewTask(
        subject="אנגלית",
        task_type="אירוע",
        title="מצגת",
        notes="קבוצה",
        difficulty="קל",
        assigned_date=date(2026, 2, 1),
        deadline=date(2026, 2, 10),
        total=3,
        completed=1,
        submitted=False,
        priority="גבוהה",
    ))

    added = next(task for task in result.tasks if task.row == 3)
    assert added.number == 2
    assert added.subject == "אנגלית"
    assert added.task_type == "אירוע"
    assert added.deadline == date(2026, 2, 10)
    event = calendar_event_for(added, date(2026, 1, 1))
    assert event is not None and event.kind is EventKind.EVENT
    ws = openpyxl.load_workbook(path, data_only=False)[TASKS_SHEET]
    assert ws["K3"].value == "=H3-TODAY()"
    assert ws["L3"].value == "=IFERROR(J3/I3,0)"


def test_add_task_to_existing_workbook_copy(workbook_copy):
    repo = ExcelRepository(workbook_copy)
    repo.load_tasks()

    result = repo.add_task(NewTask(
        subject="בדיקת הוספה",
        task_type="אירוע",
        title="משימה חדשה",
        notes="",
        difficulty="קל",
        assigned_date=None,
        deadline=date(2027, 1, 15),
        total=0,
        completed=0,
        submitted=False,
        priority="בינונית",
    ))

    created = max(result.tasks, key=lambda task: task.row)
    assert created.subject == "בדיקת הוספה"
    assert created.task_type == "אירוע"
    assert created.title == "משימה חדשה"

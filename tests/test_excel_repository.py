"""Tests for ExcelRepository reading/validation."""
from __future__ import annotations

import shutil
from datetime import date

import openpyxl
import pytest

from app.services.excel_repository import (
    ExcelRepository, WorkbookMissingError, WorkbookStructureError, normalize_header,
)


def test_missing_file(tmp_path):
    with pytest.raises(WorkbookMissingError):
        ExcelRepository(tmp_path / "nope.xlsx").load_tasks()


def test_corrupt_file(tmp_path):
    p = tmp_path / "bad.xlsx"
    p.write_bytes(b"not a zip")
    with pytest.raises(WorkbookStructureError):
        ExcelRepository(p).load_tasks()


def test_loads_real_tasks(workbook_copy):
    res = ExcelRepository(workbook_copy).load_tasks()
    assert len(res.tasks) == 22
    t = res.tasks[0]
    assert t.row == 2 and t.subject == "מחשבים 10" and t.submitted
    assert t.deadline == date(2026, 12, 13)
    assert res.columns["completed"] == "J" and res.columns["submitted"] == "M"


def test_task_parsing_details(workbook_copy):
    tasks = {t.row: t for t in ExcelRepository(workbook_copy).load_tasks().tasks}
    assert tasks[13].submitted is False          # empty M cell
    assert tasks[20].is_exam and tasks[20].priority == "גבוהה"
    assert tasks[8].completed_exercises == 0 and tasks[8].progress == 0.0
    assert tasks[9].progress == 1.0


def test_keys_unique(workbook_copy):
    res = ExcelRepository(workbook_copy).load_tasks()
    assert len({t.key for t in res.tasks}) == len(res.tasks)


def test_missing_sheet(workbook_copy):
    wb = openpyxl.load_workbook(workbook_copy)
    del wb["מערכת"]
    wb.save(workbook_copy)
    with pytest.raises(WorkbookStructureError, match="מערכת"):
        ExcelRepository(workbook_copy).load_tasks()


def test_header_mismatch_detected(workbook_copy):
    wb = openpyxl.load_workbook(workbook_copy)
    wb["משימות"]["J1"] = "משהו אחר"
    wb.save(workbook_copy)
    with pytest.raises(WorkbookStructureError, match="בוצעו תרגילים"):
        ExcelRepository(workbook_copy).load_tasks()


def test_moved_column_found_by_header(workbook_copy):
    wb = openpyxl.load_workbook(workbook_copy)
    ws = wb["משימות"]
    ws.insert_cols(5)  # shifts everything right of D
    ws["E1"] = "עמודה חדשה"
    wb.save(workbook_copy)
    res = ExcelRepository(workbook_copy).load_tasks()
    assert res.columns["completed"] == "K"
    assert res.tasks[0].subject == "מחשבים 10"


def test_invalid_cells_produce_warnings(workbook_copy):
    wb = openpyxl.load_workbook(workbook_copy)
    ws = wb["משימות"]
    ws["H3"] = "לא תאריך"
    ws["J4"] = 99
    wb.save(workbook_copy)
    res = ExcelRepository(workbook_copy).load_tasks()
    t = {t.row: t for t in res.tasks}
    assert t[3].deadline is None
    assert any("שורה 3" in w for w in res.warnings)
    assert any("שורה 4" in w for w in res.warnings)


def test_external_change_detection(workbook_copy):
    repo = ExcelRepository(workbook_copy)
    repo.load_tasks()
    assert not repo.has_external_changes()
    with open(workbook_copy, "ab") as f:
        f.write(b"x")
    assert repo.has_external_changes()


def test_normalize_header_quotes():
    assert normalize_header("סה״כ  תרגילים ") == 'סה"כ תרגילים'

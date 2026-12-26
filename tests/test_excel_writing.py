"""Tests for safe writing: updates, backups, conflicts, structure preservation."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import openpyxl
import pytest

from app.services.excel_repository import (
    ExcelRepository, ExternalModificationError, TaskUpdate, TaskValidationError,
    UnsafeWriteError, WorkbookLockedError,
)
from app.services.xlsx_patch import CellEdit, PatchError, patch_cells
from app.utils.backup_manager import BackupManager


def _loaded(path):
    repo = ExcelRepository(path)
    repo.load_tasks()
    return repo


def _task(repo, row):
    return {t.row: t for t in repo.load_tasks().tasks}[row]


def test_update_completed_and_submitted(workbook_copy):
    repo = _loaded(workbook_copy)
    res = repo.apply_updates([TaskUpdate("R16", completed=2), TaskUpdate("R13", submitted=True)])
    t = {t.row: t for t in res.tasks}
    assert t[16].completed_exercises == 2 and not t[16].submitted   # independent
    assert t[13].submitted is True
    assert repo.has_external_changes() is False


def test_submission_can_be_unset_and_all_done_not_auto_submitted(workbook_copy):
    repo = _loaded(workbook_copy)
    res = repo.apply_updates([TaskUpdate("R16", completed=3)])
    t = {t.row: t for t in res.tasks}[16]
    assert t.is_complete and t.submitted is False
    res = repo.apply_updates([TaskUpdate("R2", submitted=False)])
    assert {t.row: t for t in res.tasks}[2].submitted is False


@pytest.mark.parametrize("value", [-1, 4, 99])
def test_invalid_counts_rejected(workbook_copy, value):
    repo = _loaded(workbook_copy)
    before = workbook_copy.read_bytes()
    with pytest.raises(TaskValidationError):
        repo.apply_updates([TaskUpdate("R16", completed=value)])
    assert workbook_copy.read_bytes() == before


def test_unknown_task_rejected(workbook_copy):
    with pytest.raises(TaskValidationError):
        _loaded(workbook_copy).apply_updates([TaskUpdate("R999", completed=1)])


def test_only_j_and_m_cells_change(workbook_copy):
    before = openpyxl.load_workbook(workbook_copy)
    repo = _loaded(workbook_copy)
    repo.apply_updates([TaskUpdate("R16", completed=2, submitted=True), TaskUpdate("R20", completed=1)])
    after = openpyxl.load_workbook(workbook_copy)
    changed = set()
    for name in before.sheetnames:
        for ra, rb in zip(before[name].iter_rows(), after[name].iter_rows()):
            for a, b in zip(ra, rb):
                if a.value != b.value:
                    changed.add((name, a.coordinate))
                assert a.style_id == b.style_id or a.coordinate[0] in "JM"
    assert changed == {("משימות", "J16"), ("משימות", "M16"), ("משימות", "J20")}


def test_package_parts_preserved(workbook_copy):
    """Everything except sheet3.xml and workbook.xml is byte-identical; CF extensions survive."""
    original = {n: zipfile.ZipFile(workbook_copy).read(n) for n in zipfile.ZipFile(workbook_copy).namelist()}
    _loaded(workbook_copy).apply_updates([TaskUpdate("R16", completed=1)])
    with zipfile.ZipFile(workbook_copy) as z:
        assert z.namelist() == list(original)
        for n in original:
            if n not in ("xl/worksheets/sheet3.xml", "xl/workbook.xml"):
                assert z.read(n) == original[n], n
        sheet = z.read("xl/worksheets/sheet3.xml").decode()
    assert "x14:conditionalFormatting" in sheet and "dataBar" in sheet
    assert original["xl/worksheets/sheet3.xml"].decode().count("<f") == sheet.count("<f")


def test_formulas_untouched(workbook_copy):
    repo = _loaded(workbook_copy)
    repo.apply_updates([TaskUpdate("R16", completed=1)])
    ws = openpyxl.load_workbook(workbook_copy)["משימות"]
    assert str(ws["L16"].value).startswith("=IFERROR") and str(ws["K16"].value).startswith("=")


def test_backup_created_and_pruned(workbook_copy, tmp_path):
    mgr = BackupManager(tmp_path / "bk", max_backups=2)
    repo = _loaded(workbook_copy)
    original_hash = hashlib.sha256(workbook_copy.read_bytes()).hexdigest()
    repo.apply_updates([TaskUpdate("R16", completed=1)], backups=mgr)
    first = mgr.latest(workbook_copy)
    assert hashlib.sha256(first.read_bytes()).hexdigest() == original_hash
    for i in (2, 3):
        repo.apply_updates([TaskUpdate("R16", completed=i)], backups=mgr)
    assert len(mgr.list_backups(workbook_copy)) == 2


def test_external_modification_blocks_write(workbook_copy):
    repo = _loaded(workbook_copy)
    wb = openpyxl.load_workbook(workbook_copy)
    wb["משימות"]["D3"] = "שונה"
    wb.save(workbook_copy)
    snapshot = workbook_copy.read_bytes()
    with pytest.raises(ExternalModificationError):
        repo.apply_updates([TaskUpdate("R16", completed=1)])
    assert workbook_copy.read_bytes() == snapshot


def test_excel_lock_file_blocks_write(workbook_copy):
    repo = _loaded(workbook_copy)
    (workbook_copy.parent / ("~$" + workbook_copy.name)).write_bytes(b"x")
    before = workbook_copy.read_bytes()
    with pytest.raises(WorkbookLockedError):
        repo.apply_updates([TaskUpdate("R16", completed=1)])
    assert workbook_copy.read_bytes() == before


def test_permission_error_on_replace(workbook_copy, monkeypatch):
    repo = _loaded(workbook_copy)
    before = workbook_copy.read_bytes()

    def boom(*a, **k):
        raise PermissionError("locked")

    monkeypatch.setattr("app.services.excel_repository.os.replace", boom)
    with pytest.raises(WorkbookLockedError):
        repo.apply_updates([TaskUpdate("R16", completed=1)])
    assert workbook_copy.read_bytes() == before
    assert not list(workbook_copy.parent.glob("*.tmp"))


def test_noop_update_does_not_touch_file(workbook_copy):
    repo = _loaded(workbook_copy)
    before = workbook_copy.read_bytes()
    repo.apply_updates([TaskUpdate("R16", completed=0)])
    assert workbook_copy.read_bytes() == before


def test_patch_refuses_formula_cells(workbook_copy):
    with pytest.raises(PatchError):
        patch_cells(workbook_copy.read_bytes(), "משימות", [CellEdit(2, "L", 5)])


def test_original_workbook_never_modified(real_workbook, workbook_copy):
    before = real_workbook.read_bytes()
    _loaded(workbook_copy).apply_updates([TaskUpdate("R16", completed=1)])
    assert real_workbook.read_bytes() == before

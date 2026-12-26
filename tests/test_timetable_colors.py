from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import PatternFill
from openpyxl.styles.colors import Color

from app.models.timetable import DAY_NAMES
from app.services.excel_repository import ExcelRepository
from app.services.timetable_service import parse_timetable


def test_parser_keeps_overnight_timetable_slot():
    rows = [
        ["שעות", *DAY_NAMES],
        ["19 21:30-05:45", "לימוד", "", "", "", "", "", ""],
    ]

    timetable = parse_timetable(rows)

    assert len(timetable.slots) == 1
    assert timetable.slots[0].minutes == 495
    assert timetable.last_activity_end(0).strftime("%H:%M") == "05:45"


def test_timetable_reads_and_displays_excel_fill_colors(tmp_path):
    path = tmp_path / "timetable.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "מערכת"
    sheet.append(["שעות", "ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"])
    sheet.append(["1 08:00-09:00", "מתמטיקה", "", "", "", "", "", ""])
    sheet["A1"].fill = PatternFill(fill_type="solid", fgColor="FF112233")
    sheet["B1"].fill = PatternFill(fill_type="solid", fgColor="FF223344")
    sheet["A2"].fill = PatternFill(fill_type="solid", fgColor="FF334455")
    sheet["B2"].fill = PatternFill(fill_type="solid", fgColor="FF445566")
    sheet["C2"].fill = PatternFill(
        fill_type="solid", fgColor=Color(theme=0, tint=-0.25)
    )
    workbook.save(path)

    rows, fills = ExcelRepository(path).read_sheet_rows_with_fills("מערכת")
    timetable = parse_timetable(rows, fills)

    assert timetable.header_colors[0] == "#112233"
    assert timetable.header_colors[1] == "#223344"
    assert timetable.slots[0].fill_color == "#334455"
    assert timetable.cells[0][0].fill_color == "#445566"
    assert timetable.cells[0][1].fill_color == "#BFBFBF"

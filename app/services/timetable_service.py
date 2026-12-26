"""Parses the ``מערכת`` worksheet into a :class:`Timetable`.

Rows are not assumed to be lessons: each row is classified by its label
(``<n> HH:MM-HH:MM`` or ``* HH:MM-HH:MM`` for breaks) and each cell by its text.
"""
from __future__ import annotations

import re
from datetime import time
from typing import Any, Optional

from app.models.timetable import (
    BREAK_TEXT, DAY_NAMES, FREE_TEXT, BAND_TEXT, DND_TEXT, OTHER_TEXT, TimeSlot, Timetable, TimetableCell,
)

_LABEL = re.compile(r"^\s*(\*|\d+)?\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def _clean(v: Any) -> str:
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


def classify_cell(value: Any, fill_color: Optional[str] = None) -> TimetableCell:
    text = _clean(value)
    if not text:
        return TimetableCell("empty", fill_color=fill_color)
    if text == BREAK_TEXT:
        return TimetableCell("break", text, fill_color)
    if text == FREE_TEXT:
        return TimetableCell("free", text, fill_color)
    if text == BAND_TEXT:
        return TimetableCell("band", text, fill_color)
    if text == DND_TEXT:
        return TimetableCell("dnd", text, fill_color)
    if text == OTHER_TEXT:
        return TimetableCell("other", text, fill_color)
    return TimetableCell("lesson", text, fill_color)


def parse_timetable(
    rows: list[list[Any]], fills: Optional[list[list[Optional[str]]]] = None,
) -> Timetable:
    """Build a Timetable from raw sheet rows; returns an empty one if no header is found."""
    header_idx: Optional[int] = None
    day_cols: dict[int, int] = {}  # column index -> day index
    for i, row in enumerate(rows):
        found = {c: DAY_NAMES.index(_clean(v)) for c, v in enumerate(row)
                 if _clean(v) in DAY_NAMES[:7]}
        if len(found) >= 2:
            header_idx, day_cols = i, found
            break
    if header_idx is None:
        return Timetable()
    tt = Timetable(days=7)
    header_fills = fills[header_idx] if fills and header_idx < len(fills) else []
    tt.header_colors = [header_fills[0] if header_fills else None] + [None] * 7
    for col, day in day_cols.items():
        if col < len(header_fills):
            tt.header_colors[day + 1] = header_fills[col]
    for row_idx, row in enumerate(rows[header_idx + 1:], start=header_idx + 1):
        row_fills = fills[row_idx] if fills and row_idx < len(fills) else []
        label = _clean(row[0]) if row else ""
        m = _LABEL.match(label)
        if not m:
            continue
        start = time(int(m.group(2)), int(m.group(3)))
        end = time(int(m.group(4)), int(m.group(5)))
        if end == start:
            continue
        cells = [TimetableCell("empty") for _ in range(7)]
        for col, day in day_cols.items():
            if col < len(row):
                fill = row_fills[col] if col < len(row_fills) else None
                cells[day] = classify_cell(row[col], fill)
        tt.slots.append(TimeSlot(
            label, start, end, is_break_row=(m.group(1) == "*"),
            fill_color=row_fills[0] if row_fills else None,
        ))
        tt.cells.append(cells)
    return tt

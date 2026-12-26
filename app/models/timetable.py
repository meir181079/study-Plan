"""Weekly school timetable model (Sunday-Thursday)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from typing import Optional

DAY_NAMES = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"]
BREAK_TEXT = "הפסקה"
FREE_TEXT = "חלון"
BAND_TEXT = "להקה"
DND_TEXT = "מבוכים ודרקונים"
OTHER_TEXT = "פנאי"

def weekday_index(d: date) -> int:
    """Return 0=Sunday .. 6=Saturday for a date."""
    return (d.weekday() + 1) % 7


@dataclass(frozen=True)
class TimeSlot:
    """A row of the timetable: label, start and end time."""

    label: str
    start: time
    end: time
    is_break_row: bool = False
    fill_color: Optional[str] = None

    @property
    def minutes(self) -> int:
        duration = (self.end.hour * 60 + self.end.minute) - (self.start.hour * 60 + self.start.minute)
        return duration if duration >= 0 else duration + 24 * 60


@dataclass(frozen=True)
class TimetableCell:
    """One timetable cell with its source Excel fill color, when present."""

    kind: str
    subject: str = ""
    fill_color: Optional[str] = None


@dataclass
class Timetable:
    """Parsed timetable. ``cells[slot_index][day_index]`` with day 0=Sunday."""

    slots: list[TimeSlot] = field(default_factory=list)
    cells: list[list[TimetableCell]] = field(default_factory=list)
    days: int = 5
    header_colors: list[Optional[str]] = field(default_factory=list)

    def cell(self, slot_index: int, day: int) -> TimetableCell:
        return self.cells[slot_index][day]

    def last_activity_end(self, day: int) -> Optional[time]:
        """End time of the last scheduled activity of ``day``."""
        slot = self.last_activity_slot(day)
        return slot.end if slot else None

    def last_activity_slot(self, day: int) -> Optional[TimeSlot]:
        """Latest scheduled activity, comparing overnight end times correctly."""
        latest: Optional[TimeSlot] = None
        latest_end = -1
        for slot, row in zip(self.slots, self.cells):
            if day >= len(row) or row[day].kind in ("free", "break", "empty"):
                continue
            end = slot.end.hour * 60 + slot.end.minute
            if end <= slot.start.hour * 60 + slot.start.minute:
                end += 24 * 60
            if end > latest_end:
                latest, latest_end = slot, end
        return latest

    def first_activity_start(self, day: int) -> Optional[time]:
        for slot, row in zip(self.slots, self.cells):
            if day < len(row) and row[day].kind not in ("free", "break", "empty"):
                return slot.start
        return None

    def lessons_for_day(self, day: int) -> list[tuple[TimeSlot, TimetableCell]]:
        return [
            (s, r[day]) for s, r in zip(self.slots, self.cells)
            if day < len(r) and r[day].kind == "lesson"
        ]

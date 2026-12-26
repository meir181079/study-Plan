"""Task model mirroring one row of the ``משימות`` worksheet."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

EXAM_TYPE = "מבחן"
BAGRUT_TYPE = "בגרות"
MOCHENET_TYPE = "מתכונת"
SUBMITTED_YES = "כן"
SUBMITTED_NO = "לא"

DIFFICULTY_EASY = "קל"
DIFFICULTY_MEDIUM = "בינוני"
DIFFICULTY_HARD = "קשה"

PRIORITY_RANK = {"גבוהה": 3, "בינונית": 2, "נמוכה": 1}


@dataclass(frozen=True)
class Task:
    """A single school task. ``key`` is unique; ``number`` is column A.

    Column A numbers are NOT unique in the real workbook (several blocks restart
    at 1), so the stable identity is the worksheet row number (``key``).
    """

    row: int
    number: Optional[int]
    subject: str
    task_type: str
    title: str
    notes: str
    difficulty: str
    assigned_date: Optional[date]
    deadline: Optional[date]
    total_exercises: int
    completed_exercises: int
    submitted: bool
    priority: str
    warnings: tuple[str, ...] = field(default=(), compare=False)

    @property
    def key(self) -> str:
        return f"R{self.row}"

    @property
    def is_exam(self) -> bool:
        return self.task_type.strip() in (EXAM_TYPE, BAGRUT_TYPE, MOCHENET_TYPE)

    @property
    def is_bagrut(self) -> bool:
        return self.task_type.strip() == BAGRUT_TYPE

    @property
    def is_mochenet(self) -> bool:
        return self.task_type.strip() == MOCHENET_TYPE

    @property
    def remaining_exercises(self) -> int:
        return max(0, self.total_exercises - self.completed_exercises)

    @property
    def progress(self) -> float:
        """Completion ratio 0..1 computed in Python (not from the Excel formula)."""
        if self.total_exercises <= 0:
            return 0.0
        return min(1.0, self.completed_exercises / self.total_exercises)

    @property
    def is_complete(self) -> bool:
        return self.total_exercises > 0 and self.completed_exercises >= self.total_exercises

    @property
    def priority_rank(self) -> int:
        return PRIORITY_RANK.get(self.priority.strip(), 2)

    def days_left(self, today: date) -> Optional[int]:
        if self.deadline is None:
            return None
        return (self.deadline - today).days

    def is_overdue(self, today: date) -> bool:
        """Overdue = deadline passed and not submitted."""
        return (not self.submitted) and self.deadline is not None and self.deadline < today

    def is_active(self) -> bool:
        """Active = not yet submitted."""
        return not self.submitted

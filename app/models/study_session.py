"""Study planning result models. These are computed and never written to Excel."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class StudySession:
    """Recommended work on one task during one day."""

    day: date
    task_key: str
    subject: str
    title: str
    task_type: str
    minutes: int
    exercises: Optional[int]  # None for whole-task work (exams, single projects)
    deadline: Optional[date]
    priority: str


@dataclass
class DayPlan:
    day: date
    capacity_minutes: int
    sessions: list[StudySession] = field(default_factory=list)

    @property
    def planned_minutes(self) -> int:
        return sum(s.minutes for s in self.sessions)

    @property
    def is_full(self) -> bool:
        return self.planned_minutes >= self.capacity_minutes > 0


@dataclass(frozen=True)
class Unscheduled:
    """Work that could not be placed before its deadline. Never hidden."""

    task_key: str
    subject: str
    title: str
    deadline: Optional[date]
    minutes: int
    reason: str


@dataclass
class StudyPlan:
    days: list[DayPlan] = field(default_factory=list)
    unscheduled: list[Unscheduled] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def day(self, d: date) -> Optional[DayPlan]:
        for p in self.days:
            if p.day == d:
                return p
        return None

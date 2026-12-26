"""Application-level task operations: loading, updating, filtering, statistics, events."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Optional

from app.models.task import BAGRUT_TYPE, MOCHENET_TYPE, Task
from app.models.timetable import Timetable
from app.services import workload_calculator as wc
from app.services.excel_repository import (
    ExcelRepository, LoadResult, NewTask, TaskUpdate, TASKS_SHEET, TIMETABLE_SHEET,
)
from app.services.study_planner import build_study_plan
from app.services.timetable_service import parse_timetable
from app.models.study_session import StudyPlan
from app.utils.backup_manager import BackupManager
from app.utils.config_manager import Settings


class EventKind(str, Enum):
    EXAM = "exam"
    BAGRUT = "bagrut"
    MOCHENET = "mochenet"
    ASSIGNMENT = "assignment"
    SUBMITTED = "submitted"
    OVERDUE = "overdue"
    EVENT = "ev"


@dataclass(frozen=True)
class CalendarEvent:
    day: date
    task_key: str
    label: str
    kind: EventKind


@dataclass
class DashboardStats:
    total_active: int
    upcoming_exams: int
    upcoming_assignments: int
    overdue: int
    submitted: int
    overall_progress: float
    remaining_minutes: int
    nearest: list[Task]


@dataclass
class TaskFilter:
    subject: Optional[str] = None
    task_type: Optional[str] = None
    priority: Optional[str] = None
    submitted: Optional[bool] = None
    deadline_from: Optional[date] = None
    deadline_to: Optional[date] = None


def calendar_event_for(task: Task, today: date) -> Optional[CalendarEvent]:
    """One event per task on its deadline date (None if there is no valid deadline)."""
    if task.deadline is None:
        return None
    if task.submitted:
        kind = EventKind.SUBMITTED
    elif task.is_overdue(today):
        kind = EventKind.OVERDUE
    elif task.is_bagrut:
        kind = EventKind.BAGRUT
    elif task.is_mochenet:
        kind = EventKind.MOCHENET
    elif task.task_type.strip() == "אירוע":
        kind = EventKind.EVENT
    elif task.is_exam:
        kind = EventKind.EXAM
    else:
        kind = EventKind.ASSIGNMENT
    return CalendarEvent(task.deadline, task.key, f"{task.subject} – {task.title}", kind)


class TaskService:
    """Holds the loaded tasks and coordinates repository, planner and statistics."""

    def __init__(self, repository: ExcelRepository, settings: Settings,
                 backups: Optional[BackupManager] = None) -> None:
        self.repository = repository
        self.settings = settings
        self.backups = backups
        self.tasks: list[Task] = []
        self.warnings: list[str] = []
        self._timetable: Optional[Timetable] = None

    # ----- loading / updating ------------------------------------------
    def refresh(self) -> LoadResult:
        result = self.repository.load_tasks()
        self._apply(result)
        try:
            rows, fills = self.repository.read_sheet_rows_with_fills(TIMETABLE_SHEET)
            self._timetable = parse_timetable(rows, fills)
        except Exception:  # timetable problems must not block task display
            self._timetable = Timetable()
            self.warnings.append("לא ניתן היה לקרוא את מערכת השעות")
        return result

    def save_changes(self, updates: list[TaskUpdate]) -> LoadResult:
        result = self.repository.apply_updates(updates, self.backups)
        self._apply(result)
        return result

    def add_task(self, task: NewTask) -> LoadResult:
        result = self.repository.add_task(task, self.backups)
        self._apply(result)
        return result

    def _apply(self, result: LoadResult) -> None:
        self.tasks = result.tasks
        self.warnings = list(result.warnings)

    @property
    def timetable(self) -> Timetable:
        return self._timetable or Timetable()

    def get(self, key: str) -> Optional[Task]:
        return next((t for t in self.tasks if t.key == key), None)

    # ----- queries ---------------------------------------------------------
    def subjects(self) -> list[str]:
        return sorted({t.subject for t in self.tasks})

    def task_types(self) -> list[str]:
        return sorted(
            {t.task_type for t in self.tasks if t.task_type}
            | {BAGRUT_TYPE, MOCHENET_TYPE}
        )

    def filtered(self, flt: TaskFilter) -> list[Task]:
        out = []
        for t in self.tasks:
            if flt.subject and t.subject != flt.subject:
                continue
            if flt.task_type and t.task_type != flt.task_type:
                continue
            if flt.priority and t.priority != flt.priority:
                continue
            if flt.submitted is not None and t.submitted != flt.submitted:
                continue
            if flt.deadline_from and (t.deadline is None or t.deadline < flt.deadline_from):
                continue
            if flt.deadline_to and (t.deadline is None or t.deadline > flt.deadline_to):
                continue
            out.append(t)
        return sorted(out, key=lambda t: (t.deadline or date.max, t.row))

    def stats(self, today: date, nearest_count: int = 5) -> DashboardStats:
        active = [t for t in self.tasks if t.is_active()]
        total_ex = sum(t.total_exercises for t in self.tasks)
        done_ex = sum(min(t.completed_exercises, t.total_exercises) for t in self.tasks)
        upcoming = [t for t in active if t.deadline is not None and t.deadline >= today]
        nearest = sorted(active, key=lambda t: (t.deadline or date.max, t.row))[:nearest_count]
        return DashboardStats(
            total_active=len(active),
            upcoming_exams=sum(1 for t in upcoming if t.is_exam),
            upcoming_assignments=sum(1 for t in upcoming if not t.is_exam),
            overdue=sum(1 for t in active if t.is_overdue(today)),
            submitted=sum(1 for t in self.tasks if t.submitted),
            overall_progress=(done_ex / total_ex) if total_ex else 0.0,
            remaining_minutes=wc.total_remaining_minutes(self.tasks, self.settings),
            nearest=nearest,
        )

    def calendar_events(self, today: date) -> list[CalendarEvent]:
        events = [e for t in self.tasks if (e := calendar_event_for(t, today))]
        return sorted(events, key=lambda e: (e.day, e.label))

    def events_on(self, day: date, today: date) -> list[CalendarEvent]:
        return [e for e in self.calendar_events(today) if e.day == day]

    def study_plan(self, today: date) -> StudyPlan:
        return build_study_plan(self.tasks, self.settings, today)

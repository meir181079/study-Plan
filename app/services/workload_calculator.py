"""Effort estimation, study capacity and workload aggregation."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from app.models.task import Task
from app.models.timetable import weekday_index
from app.utils.config_manager import Settings


STUDY_MINUTES_BY_WEEKDAY = (
    "study_sunday_minutes", "study_monday_minutes", "study_tuesday_minutes",
    "study_wednesday_minutes", "study_thursday_minutes", "study_friday_minutes",
    "study_saturday_minutes",
)


def difficulty_multiplier(task: Task, settings: Settings) -> float:
    return float(settings.difficulty_multipliers.get(task.difficulty.strip(), 1.0))


def is_whole_task(task: Task, settings: Settings) -> bool:
    """True when the exercise count is not a meaningful measure of effort.

    Bagrut tasks are always estimated as a whole. Small exams and single-item
    tasks are also estimated as a whole instead of per exercise.
    """
    if task.is_bagrut:
        return True
    if task.is_exam:
        return task.total_exercises < settings.exam_min_exercises
    return task.total_exercises <= 1


def whole_task_minutes(task: Task, settings: Settings) -> int:
    if task.is_bagrut:
        return settings.bagrut_prep_minutes
    base = settings.exam_prep_minutes if task.is_exam else settings.single_task_minutes
    return base


def minutes_per_unit(task: Task, settings: Settings) -> float:
    """Minutes for one exercise (or for the whole task if it is a whole-task)."""
    mult = difficulty_multiplier(task, settings)
    if is_whole_task(task, settings):
        return whole_task_minutes(task, settings) * mult
    return settings.minutes_per_exercise * mult


def estimate_remaining_minutes(task: Task, settings: Settings) -> int:
    """Remaining study minutes (0 when all exercises are done)."""
    if task.submitted:
        return 0
    if task.is_bagrut:
        if task.total_exercises > 0 and task.remaining_exercises <= 0:
            return 0
        fraction = task.remaining_exercises / task.total_exercises if task.total_exercises else 1.0
        return max(1, math.ceil(whole_task_minutes(task, settings) *
                                difficulty_multiplier(task, settings) * fraction))
    if task.total_exercises <= 0 or task.remaining_exercises <= 0:
        return 0
    mult = difficulty_multiplier(task, settings)
    if is_whole_task(task, settings):
        fraction = task.remaining_exercises / task.total_exercises
        return max(1, math.ceil(whole_task_minutes(task, settings) * mult * fraction))
    return math.ceil(task.remaining_exercises * settings.minutes_per_exercise * mult)


def total_remaining_minutes(tasks: list[Task], settings: Settings) -> int:
    return sum(estimate_remaining_minutes(t, settings) for t in tasks if t.is_active())


def study_minutes_for_day(day: date, settings: Settings) -> int:
    """Configured study capacity for the weekday of ``day``."""
    field = STUDY_MINUTES_BY_WEEKDAY[weekday_index(day)]
    return max(0, int(getattr(settings, field)))


def last_schedulable_day(task: Task, today: date) -> Optional[date]:
    """Last day on which work may be placed: never after the deadline.

    Exams: the day before (you cannot study after sitting it). Others: the
    deadline day itself. Never earlier than today for a still-due task.
    """
    if task.deadline is None or task.deadline < today:
        return None
    last = task.deadline - timedelta(days=1) if task.is_exam else task.deadline
    return max(last, today)


def daily_demand(tasks: list[Task], settings: Settings, today: date) -> dict[date, float]:
    """Unconstrained demand: each task's remaining minutes spread evenly over its window.

    Compared against capacity this reveals overloaded days even when the planner
    cannot fit everything.
    """
    demand: dict[date, float] = defaultdict(float)
    for t in tasks:
        if not t.is_active():
            continue
        minutes = estimate_remaining_minutes(t, settings)
        last = last_schedulable_day(t, today)
        if minutes <= 0 or last is None:
            continue
        days = (last - today).days + 1
        for i in range(days):
            demand[today + timedelta(days=i)] += minutes / days
    return dict(demand)


def minutes_by_subject(tasks: list[Task], settings: Settings) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for t in tasks:
        if t.is_active():
            out[t.subject] += estimate_remaining_minutes(t, settings)
    return dict(out)


def week_start(d: date) -> date:
    """Sunday that starts the week containing ``d``."""
    return d - timedelta(days=weekday_index(d))


def minutes_by_week(daily: dict[date, float]) -> dict[date, float]:
    out: dict[date, float] = defaultdict(float)
    for d, m in daily.items():
        out[week_start(d)] += m
    return dict(sorted(out.items()))

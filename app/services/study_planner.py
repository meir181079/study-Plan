"""Study planning engine.

Distributes remaining work over the days before each deadline using:
* capacity-weighted fair shares (spreads work, avoids last-minute cramming),
* an earliest-deadline-first feasibility top-up (work that must start today to
  stay feasible is never postponed),
* urgency/priority ordering with subject balancing when capacity is tight.

Nothing is ever scheduled after a deadline and nothing unfinished is dropped:
work that cannot fit is reported in ``StudyPlan.unscheduled``. The plan is
computed in memory only and never written to Excel.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from app.models.study_session import DayPlan, StudyPlan, StudySession, Unscheduled
from app.models.task import Task
from app.services import workload_calculator as wc
from app.utils.config_manager import Settings

PLAN_DAYS = 14
WHOLE_TASK_STEP_MINUTES = 15


@dataclass
class _Item:
    task: Task
    last: date
    units_left: int
    unit_minutes: float
    exercise_based: bool

    @property
    def minutes_left(self) -> int:
        return math.ceil(self.units_left * self.unit_minutes)


def _build_item(task: Task, today: date, settings: Settings) -> Optional[_Item]:
    minutes = wc.estimate_remaining_minutes(task, settings)
    last = wc.last_schedulable_day(task, today)
    if minutes <= 0 or last is None:
        return None
    if wc.is_whole_task(task, settings):
        step = WHOLE_TASK_STEP_MINUTES
        return _Item(task, last, math.ceil(minutes / step), float(step), False)
    unit = settings.minutes_per_exercise * wc.difficulty_multiplier(task, settings)
    return _Item(task, last, task.remaining_exercises, unit, True)


def build_study_plan(
    tasks: list[Task],
    settings: Settings,
    today: date,
) -> StudyPlan:
    """Compute the daily study plan starting at ``today``."""
    plan = StudyPlan()
    plan_end = today + timedelta(days=PLAN_DAYS - 1)
    items: list[_Item] = []
    for t in tasks:
        if not t.is_active():
            continue
        item = _build_item(t, today, settings)
        if item is not None:
            if item.last <= plan_end:
                items.append(item)
        elif t.deadline is not None and t.deadline < today and wc.estimate_remaining_minutes(t, settings) > 0:
            plan.unscheduled.append(Unscheduled(
                t.key, t.subject, t.title, t.deadline,
                wc.estimate_remaining_minutes(t, settings), "המועד חלף וטרם הושלם"))
        elif t.deadline is None and wc.estimate_remaining_minutes(t, settings) > 0:
            plan.unscheduled.append(Unscheduled(
                t.key, t.subject, t.title, None,
                wc.estimate_remaining_minutes(t, settings), "אין תאריך יעד תקין"))
        elif t.is_complete:
            plan.warnings.append(f"{t.subject} – {t.title}: הושלמה אך טרם סומנה כהוגשה")

    days = [today + timedelta(days=i) for i in range(PLAN_DAYS)]
    capacity = {
        d: wc.study_minutes_for_day(d, settings)
        for d in days
    }
    plan.days = [DayPlan(d, capacity[d]) for d in days]
    plan_by_day = {p.day: p for p in plan.days}

    for d in days:
        live = [i for i in items if i.units_left > 0 and i.last >= d]
        if not live:
            continue
        cap_left = capacity[d]
        alloc: dict[str, int] = defaultdict(int)
        subj_minutes: dict[str, float] = defaultdict(float)

        def urgency(it: _Item) -> tuple:
            return ((it.last - d).days, -it.task.priority_rank, subj_minutes[it.task.subject], it.task.row)

        def give(it: _Item, units: int) -> None:
            nonlocal cap_left
            units = min(units, it.units_left - alloc[it.task.key],
                        int(cap_left // it.unit_minutes))
            if units <= 0:
                return
            alloc[it.task.key] += units
            minutes = units * it.unit_minutes
            cap_left -= minutes
            subj_minutes[it.task.subject] += minutes

        # 1) capacity-weighted fair share, most urgent first
        for it in sorted(live, key=urgency):
            future_cap = sum(capacity[x] for x in days if d <= x <= it.last)
            if future_cap <= 0:
                continue
            share = math.ceil(it.units_left * capacity[d] / future_cap)
            give(it, share)

        # 2) EDF feasibility: minimum work needed today to keep deadlines reachable
        by_last = sorted(live, key=lambda i: (i.last, -i.task.priority_rank, i.task.row))
        required = 0.0
        for dl in sorted({i.last for i in live}):
            demand = sum(i.minutes_left for i in live if i.last <= dl)
            later_cap = sum(capacity[x] for x in days if d < x <= dl)
            required = max(required, demand - later_cap)
        planned = sum(alloc[i.task.key] * i.unit_minutes for i in live)
        if planned < required:
            for it in by_last:
                if planned >= required or cap_left < it.unit_minutes:
                    break
                missing = math.ceil((required - planned) / it.unit_minutes)
                before = alloc[it.task.key]
                give(it, missing)
                planned += (alloc[it.task.key] - before) * it.unit_minutes

        for it in live:
            n = alloc.get(it.task.key, 0)
            if n <= 0:
                continue
            it.units_left -= n
            plan_by_day[d].sessions.append(StudySession(
                day=d, task_key=it.task.key, subject=it.task.subject, title=it.task.title,
                task_type=it.task.task_type, minutes=math.ceil(n * it.unit_minutes),
                exercises=n if it.exercise_based else None,
                deadline=it.task.deadline, priority=it.task.priority))
        plan_by_day[d].sessions.sort(
            key=lambda s: (s.deadline or date.max, -_rank(s.priority), s.subject))

    for it in items:
        if it.units_left > 0:
            plan.unscheduled.append(Unscheduled(
                it.task.key, it.task.subject, it.task.title, it.task.deadline,
                it.minutes_left, "אין מספיק זמן פנוי לפני המועד"))
    for u in plan.unscheduled:
        when = f" עד {u.deadline.strftime('%d/%m')}" if u.deadline else ""
        plan.warnings.append(f"{u.subject} – {u.title}: חסרות כ-{u.minutes} דקות{when} ({u.reason})")
    return plan


def _rank(priority: str) -> int:
    return {"גבוהה": 3, "בינונית": 2, "נמוכה": 1}.get(priority.strip(), 2)

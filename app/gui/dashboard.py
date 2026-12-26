"""Dashboard: seven-day task summary, timetable availability, and deadlines."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget,
)

from app.gui import theme
from app.gui.app_context import AppContext
from app.models.task import Task
from app.models.timetable import Timetable, weekday_index


NEXT_DAYS = 14


def format_minutes(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h}:{m:02d} ש׳" if h else f"{m} דק׳"


def next_school_year_end(today: date) -> date:
    """Return June 30 of the current or next calendar year."""
    end = date(today.year, 6, 30)
    return end if today <= end else date(today.year + 1, 6, 30)


def free_periods_in_next_week(timetable: Timetable, today: date) -> int:
    """Count timetable periods marked free, excluding periods used by activities."""
    free_periods = 0
    for offset in range(NEXT_DAYS):
        day_index = weekday_index(today + timedelta(days=offset))
        free_periods += sum(
            1 for row in timetable.cells
            if day_index < len(row) and row[day_index].kind == "free"
        )
    return free_periods


class StatCard(QFrame):
    def __init__(self, caption: str, color: str) -> None:
        super().__init__()
        self.setObjectName("card")
        self.value = QLabel("0")
        self.value.setObjectName("cardValue")
        self.value.setStyleSheet(f"color: {color};")
        self.value.setAlignment(Qt.AlignCenter)
        cap = QLabel(caption)
        cap.setObjectName("cardCaption")
        cap.setAlignment(Qt.AlignCenter)
        cap.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.addWidget(self.value)
        lay.addWidget(cap)

    def set(self, text: str) -> None:
        self.value.setText(text)


class DashboardView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        title = QLabel("לוח בקרה")
        title.setObjectName("title")
        self.cards = {
            "assign": StatCard("משימות ב-14 הימים הקרובים", theme.BLUE2),
            "exams": StatCard("מבחנים ב-14 הימים הקרובים",  theme.BLUE2),
            "bagrut": StatCard("בגרויות ב-14 הימים הקרובים", theme.BLUE2),
            "submitted": StatCard("הוגשו ב-14 הימים הקרובים",  theme.BLUE2),
            #"free": StatCard("חלונות פנויים ב-14 הימים הקרובים", theme.BLUE),
            "year_days": StatCard("ימים עד סוף שנת הלימודים",  theme.BLUE2),
        }
        grid = QGridLayout()
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, 0, i)
            grid.setColumnStretch(i, 1)
        self.exams_box = QVBoxLayout()
        self.assignments_box = QVBoxLayout()
        self.bagrut_box = QVBoxLayout()
        lists_host = QWidget()
        lists_host.setLayoutDirection(Qt.LeftToRight)
        lists = QHBoxLayout(lists_host)
        lists.addLayout(self._section("מבחנים ב-14 הימים הקרובים", self.exams_box,), 1)
        lists.addLayout(self._section("משימות ב-14 הימים הקרובים", self.assignments_box), 1)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(grid)
        layout.addWidget(lists_host, 2)
        layout.addLayout(
            self._section("בגרויות ב-14 הימים הקרובים", self.bagrut_box), 1
        )
        ctx.changed.connect(self.refresh)
        self.refresh()

    @staticmethod
    def _section(title: str, box: QVBoxLayout) -> QVBoxLayout:
        outer = QVBoxLayout()
        head = QLabel(title)
        head.setStyleSheet("font-weight: 600; font-size: 13pt;")
        head.setAlignment(Qt.AlignCenter)
        outer.addWidget(head)
        outer.addLayout(box)
        outer.addStretch(1)
        return outer

    def refresh(self) -> None:
        svc = self.ctx.service
        today = self.ctx.today()
        if not svc or not self.ctx.loaded:
            for c in self.cards.values():
                c.set("—")
            self._clear(self.exams_box)
            self._clear(self.assignments_box)
            self._clear(self.bagrut_box)
            return
        end = today + timedelta(days=NEXT_DAYS - 1)
        due_soon = [
            t for t in svc.tasks
            if t.deadline is not None and today <= t.deadline <= end
        ]
        active = [t for t in due_soon if t.is_active()]
        exams = sorted(
            (t for t in active if t.is_exam and not t.is_bagrut),
            key=lambda t: (t.deadline, t.row),
        )
        bagrut = sorted(
            (t for t in active if t.is_bagrut),
            key=lambda t: (t.deadline, t.row),
        )
        assignments = sorted(
            (t for t in active if not t.is_exam),
            key=lambda t: (t.deadline, t.row),
        )
        self.cards["assign"].set(str(len(assignments)))
        self.cards["exams"].set(str(len(exams)))
        self.cards["bagrut"].set(str(len(bagrut)))
        self.cards["submitted"].set(str(sum(1 for t in due_soon if t.submitted)))
        #self.cards["free"].set(str(free_periods_in_next_week(svc.timetable, today)))
        self.cards["year_days"].set(str((next_school_year_end(today) - today).days))
        self._fill_tasks(self.exams_box, exams, today, "אין מבחנים להצגה")
        self._fill_tasks(self.assignments_box, assignments, today, "אין משימות להצגה")
        self._fill_tasks(self.bagrut_box, bagrut, today, "אין בגרויות להצגה")

    @staticmethod
    def _clear(box: QVBoxLayout) -> None:
        while box.count():
            w = box.takeAt(0).widget()
            if w:
                w.deleteLater()

    def _fill_tasks(
        self, box: QVBoxLayout, tasks: list[Task], today: date, empty_text: str,
    ) -> None:
        self._clear(box)
        if not tasks:
            box.addWidget(QLabel(empty_text))
        for task in tasks:
            days = task.days_left(today)
            color = theme.deadline_color(days, task.submitted)
            when = "—" if days is None else (
                "היום" if days == 0 else f"בעוד {days} ימים" if days > 0 else f"באיחור {-days} ימים"
            )
            row = QWidget()
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(6, 4, 6, 4)
            label = QLabel(
                f"<b>{task.subject}</b> – {task.title} &nbsp; ({task.task_type}) &nbsp; "
                f"{task.deadline.strftime('%d/%m') if task.deadline else ''} · {when}"
            )
            label.setStyleSheet(f"border-right: 5px solid {color}; padding: 6px 10px; background: {theme.CARD};")
            progress = QProgressBar()
            progress.setRange(0, 100)
            percent = round(task.progress * 100)
            progress.setValue(percent)
            progress.setFormat(f"{percent}% ({task.completed_exercises}/{task.total_exercises})")
            row_layout.addWidget(label)
            row_layout.addWidget(progress)
            box.addWidget(row)

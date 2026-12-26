"""Daily study plan: overview of upcoming days and the selected day's sessions."""
from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDateEdit, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.gui import theme
from app.gui.app_context import AppContext
from app.gui.dashboard import format_minutes
from app.models.timetable import DAY_NAMES, weekday_index

HEADERS = ["מקצוע", "משימה", "עבודה מומלצת", "משך", "יעד", "עדיפות"]


class StudyPlanView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.plan = None
        title = QLabel("תוכנית לימוד")
        title.setObjectName("title")
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        prev_b, next_b, today_b = QPushButton("◀ יום קודם"), QPushButton("יום הבא ▶"), QPushButton("היום")
        prev_b.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(-1)))
        next_b.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(1)))
        today_b.clicked.connect(self._go_today)
        self.date_edit.dateChanged.connect(self._show_day)
        bar = QHBoxLayout()
        for w in (prev_b, today_b, next_b, self.date_edit):
            bar.addWidget(w)
        bar.addStretch(1)

        self.days_list = QListWidget()
        self.days_list.setFixedWidth(240)
        self.days_list.currentRowChanged.connect(self._pick_day)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.day_summary = QLabel("")
        self.day_summary.setStyleSheet("font-weight: 600;")
        self.warnings = QLabel("")
        self.warnings.setWordWrap(True)
        self.warnings.setTextFormat(Qt.RichText)

        right = QVBoxLayout()
        right.addWidget(self.day_summary)
        right.addWidget(self.table, 1)
        right.addWidget(self.warnings)
        body = QHBoxLayout()
        body.addWidget(self.days_list)
        body.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(bar)
        layout.addLayout(body, 1)
        ctx.changed.connect(self.refresh)
        ctx.settings_changed.connect(self.refresh)
        self._go_today()
        self.refresh()

    def _go_today(self) -> None:
        t = self.ctx.today()
        self.date_edit.setDate(QDate(t.year, t.month, t.day))

    def refresh(self) -> None:
        svc = self.ctx.service
        self.plan = svc.study_plan(self.ctx.today()) if svc and self.ctx.loaded else None
        self.days_list.blockSignals(True)
        self.days_list.clear()
        if self.plan:
            for p in self.plan.days:
                over = p.planned_minutes >= p.capacity_minutes > 0
                item = QListWidgetItem(
                    f"{DAY_NAMES[weekday_index(p.day)]} {p.day:%d/%m} · {format_minutes(p.planned_minutes)}"
                    f" / {format_minutes(p.capacity_minutes)}")
                #if over:
                #    item.setForeground(Qt.GlobalColor.red)
                self.days_list.addItem(item)
        self.days_list.blockSignals(False)
        self._show_day()
        if self.plan and self.plan.warnings:
            lines = "".join(f"<li>{w}</li>" for w in self.plan.warnings)
            self.warnings.setText(f"<b style='color:{theme.RED}'>אזהרות עומס / עבודה שלא שובצה:</b><ul>{lines}</ul>")
        else:
            self.warnings.setText("")

    def _pick_day(self, row: int) -> None:
        if self.plan and 0 <= row < len(self.plan.days):
            d = self.plan.days[row].day
            self.date_edit.setDate(QDate(d.year, d.month, d.day))

    def _show_day(self) -> None:
        qd = self.date_edit.date()
        from datetime import date
        d = date(qd.year(), qd.month(), qd.day())
        self.table.setRowCount(0)
        day = self.plan.day(d) if self.plan else None
        if day is None:
            self.day_summary.setText("אין תוכנית ליום זה (מחוץ לטווח התכנון)")
            return
        for i, p in enumerate(self.plan.days):
            if p.day == d:
                self.days_list.blockSignals(True)
                self.days_list.setCurrentRow(i)
                self.days_list.blockSignals(False)
        self.day_summary.setText(
            f"{DAY_NAMES[weekday_index(d)]} {d:%d/%m/%Y} · מתוכנן {format_minutes(day.planned_minutes)}"
            f" מתוך {format_minutes(day.capacity_minutes)} זמינים")
        self.table.setRowCount(len(day.sessions))
        for r, s in enumerate(day.sessions):
            work = f"{s.exercises} תרגילים" if s.exercises is not None else f"{s.minutes} דקות"
            vals = [s.subject, f"{s.title} ({s.task_type})", work, format_minutes(s.minutes),
                    s.deadline.strftime("%d/%m") if s.deadline else "—", s.priority]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))

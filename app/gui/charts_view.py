"""Workload charts (matplotlib embedded in Qt). Hebrew text passes through ``hebrew()``."""
from __future__ import annotations

from datetime import date, timedelta

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from app.gui import theme
from app.gui.app_context import AppContext
from app.gui.bidi import configure_fonts, hebrew
from app.services import workload_calculator as wc

configure_fonts()


class _Chart(QWidget):
    """A figure canvas with a hover read-out."""

    def __init__(self) -> None:
        super().__init__()
        self.figure = Figure(figsize=(8, 4), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.readout = QLabel("העבר עכבר מעל עמודה לפרטים")
        self.tips: list[tuple[object, str]] = []
        lay = QVBoxLayout(self)
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.readout)
        self.canvas.mpl_connect("motion_notify_event", self._hover)

    def _hover(self, event) -> None:
        for patch, text in self.tips:
            if patch.contains(event)[0]:
                self.readout.setText(text)
                return

    def register(self, patches, texts: list[str]) -> None:
        self.tips = list(zip(patches, texts))


def _fmt_hours(minutes: float) -> float:
    return round(minutes / 60.0, 2)


class ChartsView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        title = QLabel("גרפי עומס")
        title.setObjectName("title")
        today = ctx.today()
        self.from_edit = QDateEdit(QDate(today.year, today.month, today.day))
        self.to_edit = QDateEdit(QDate(today.year, today.month, today.day).addDays(14))
        for e in (self.from_edit, self.to_edit):
            e.setCalendarPopup(True)
            e.setDisplayFormat("dd/MM/yyyy")
            e.dateChanged.connect(self.refresh)
        rng = QHBoxLayout()
        rng.addWidget(QLabel("מתאריך"))
        rng.addWidget(self.from_edit)
        rng.addWidget(QLabel("עד תאריך"))
        rng.addWidget(self.to_edit)
        rng.addStretch(1)
        self.daily, self.weekly = _Chart(), _Chart()
        self.subjects, self.progress = _Chart(), _Chart()
        self.tabs = QTabWidget()
        daily_page = QWidget()
        dl = QVBoxLayout(daily_page)
        dl.addLayout(rng)
        dl.addWidget(self.daily, 1)
        self.tabs.addTab(daily_page, "שעות לימוד יומיות")
        self.tabs.addTab(self.weekly, "התפלגות שבועית")
        self.tabs.addTab(self.subjects, "עומס לפי מקצוע")
        self.tabs.addTab(self.progress, "התקדמות משימות")
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.tabs, 1)
        ctx.changed.connect(self.refresh)
        ctx.settings_changed.connect(self.refresh)
        self.refresh()

    # data is computed from the same calculators used by the planner
    def _demand(self):
        svc = self.ctx.service
        if not svc or not self.ctx.loaded:
            return {}
        return wc.daily_demand(svc.tasks, self.ctx.settings, self.ctx.today())

    def refresh(self) -> None:
        self._draw_daily()
        self._draw_weekly()
        self._draw_subjects()
        self._draw_progress()
        for c in (self.daily, self.weekly, self.subjects, self.progress):
            c.canvas.draw_idle()

    def _range(self) -> tuple[date, date]:
        f, t = self.from_edit.date(), self.to_edit.date()
        start, end = date(f.year(), f.month(), f.day()), date(t.year(), t.month(), t.day())
        return (start, end) if start <= end else (end, start)

    def _draw_daily(self) -> None:
        ch = self.daily
        ch.figure.clear()
        ax = ch.figure.add_subplot(111)
        start, end = self._range()
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        demand = self._demand()
        cap = [wc.study_minutes_for_day(d, self.ctx.settings) for d in days]
        hours = [_fmt_hours(demand.get(d, 0.0)) for d in days]
        colors = [theme.RED if demand.get(d, 0.0) > c else theme.BLUE for d, c in zip(days, cap)]
        bars = ax.bar(range(len(days)), hours, color=colors)
        ax.step([i - 0.5 for i in range(len(days))] + [len(days) - 0.5],
                [_fmt_hours(c) for c in cap] + [_fmt_hours(cap[-1])], where="post",
                color=theme.YELLOW, linestyle="--", label=hebrew("זמן פנוי"))
        step = max(1, len(days) // 15)
        ax.set_xticks(range(0, len(days), step))
        ax.set_xticklabels([days[i].strftime("%d/%m") for i in range(0, len(days), step)], rotation=45)
        ax.set_xlabel(hebrew("תאריך"))
        ax.set_ylabel(hebrew("שעות"))
        ax.set_title(hebrew("עומס לימוד יומי מוערך מול זמן פנוי - אדום: עומס יתר"))
        ax.legend()
        ch.register(bars, [f"{d:%d/%m/%Y}: עומס {h} ש׳ מתוך {_fmt_hours(c)} ש׳ פנויות"
                           for d, h, c in zip(days, hours, cap)])

    def _draw_weekly(self) -> None:
        ch = self.weekly
        ch.figure.clear()
        ax = ch.figure.add_subplot(111)
        weeks = wc.minutes_by_week(self._demand())
        labels = [w.strftime("%d/%m") for w in weeks]
        vals = [_fmt_hours(m) for m in weeks.values()]
        bars = ax.bar(range(len(vals)), vals, color=theme.BLUE)
        ax.set_xticks(range(len(vals)))
        ax.set_xticklabels(labels)
        ax.set_xlabel(hebrew("תחילת שבוע"))
        ax.set_ylabel(hebrew("שעות"))
        ax.set_title(hebrew("התפלגות עומס שבועית"))
        ch.register(bars, [f"שבוע מתחיל {l}: {v} ש׳" for l, v in zip(labels, vals)])

    def _draw_subjects(self) -> None:
        ch = self.subjects
        ch.figure.clear()
        ax = ch.figure.add_subplot(111)
        svc = self.ctx.service
        data = wc.minutes_by_subject(svc.tasks, self.ctx.settings) if svc and self.ctx.loaded else {}
        items = sorted(data.items(), key=lambda kv: kv[1])
        vals = [_fmt_hours(m) for _, m in items]
        bars = ax.barh(range(len(items)), vals, color=theme.BLUE)
        ax.set_yticks(range(len(items)))
        ax.set_yticklabels([hebrew(s) for s, _ in items])
        ax.set_xlabel(hebrew("שעות נותרות"))
        ax.set_title(hebrew("עומס נותר לפי מקצוע"))
        ch.register(bars, [f"{s}: {v} ש׳ נותרו" for (s, _), v in zip(items, vals)])

    def _draw_progress(self) -> None:
        ch = self.progress
        ch.figure.clear()
        ax = ch.figure.add_subplot(111)
        svc = self.ctx.service
        tasks = [t for t in (svc.tasks if svc and self.ctx.loaded else []) if t.is_active()]
        tasks.sort(key=lambda t: t.progress)
        vals = [round(t.progress * 100) for t in tasks]
        bars = ax.barh(range(len(tasks)), vals, color=theme.GREEN)
        ax.set_yticks(range(len(tasks)))
        ax.set_yticklabels([hebrew(f"{t.subject} – {t.title}")[:40] for t in tasks], fontsize=8)
        ax.set_xlim(0, 100)
        ax.set_xlabel(hebrew("אחוז התקדמות"))
        ax.set_title(hebrew("התקדמות במשימות פעילות"))
        ch.register(bars, [f"{t.subject} – {t.title}: {v}% ({t.completed_exercises}/{t.total_exercises})"
                           for t, v in zip(tasks, vals)])

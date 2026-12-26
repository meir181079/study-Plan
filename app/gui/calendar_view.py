"""Calendar: monthly/weekly grid with deadline events and a details panel."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from app.gui import theme
from app.gui.app_context import AppContext
from app.models.timetable import DAY_NAMES, weekday_index
from app.services.task_service import CalendarEvent

MONTH_NAMES = ["", "ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני",
               "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]


def month_grid_start(year: int, month: int) -> date:
    """Sunday on/before the 1st of the month."""
    first = date(year, month, 1)
    return first - timedelta(days=weekday_index(first))


def visible_days(anchor: date, mode: str) -> list[date]:
    """Dates shown for ``anchor`` in 'month' (full weeks) or 'week' mode."""
    if mode == "week":
        start = anchor - timedelta(days=weekday_index(anchor))
        return [start + timedelta(days=i) for i in range(7)]
    start = month_grid_start(anchor.year, anchor.month)
    last = date(anchor.year, anchor.month, calendar.monthrange(anchor.year, anchor.month)[1])
    weeks = ((last - start).days // 7) + 1
    return [start + timedelta(days=i) for i in range(weeks * 7)]


def shift_anchor(anchor: date, mode: str, direction: int) -> date:
    if mode == "week":
        return anchor + timedelta(days=7 * direction)
    month = anchor.month - 1 + direction
    year = anchor.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def iso(text: str) -> str:
    """Isolate a numeric run (dates, fractions) so it keeps its order inside RTL text."""
    return f"\u2066{text}\u2069"


class CalendarView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.mode = "month"
        self.anchor = ctx.today()
        title = QLabel("לוח שנה")
        title.setObjectName("title")
        self.heading = QLabel("")
        self.heading.setStyleSheet("font-size: 14pt; font-weight: 600;")
        prev_b, next_b, today_b = QPushButton("◀ הקודם"), QPushButton("הבא ▶"), QPushButton("היום")
        self.month_b, self.week_b = QPushButton("חודשי"), QPushButton("שבועי")
        for b in (self.month_b, self.week_b):
            b.setCheckable(True)
        self.month_b.setChecked(True)
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.month_b)
        group.addButton(self.week_b)
        prev_b.clicked.connect(lambda: self._move(-1))
        next_b.clicked.connect(lambda: self._move(1))
        today_b.clicked.connect(self._today)
        self.month_b.clicked.connect(lambda: self._set_mode("month"))
        self.week_b.clicked.connect(lambda: self._set_mode("week"))
        bar = QHBoxLayout()
        for w in (prev_b, today_b, next_b, self.heading):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.month_b)
        bar.addWidget(self.week_b)

        legend = QHBoxLayout()
        for kind, name in theme.EVENT_NAMES.items():
            dot = QLabel(f"● {name}")
            dot.setStyleSheet(f"color: {theme.EVENT_COLORS[kind]}; font-weight: 600;")
            legend.addWidget(dot)
        legend.addStretch(1)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(2)

        self.details = QFrame()
        self.details.setObjectName("card")
        self.details.setFixedWidth(300)
        self.details_label = QLabel("בחר משימה בלוח כדי לראות פרטים")
        self.details_label.setWordWrap(True)
        self.details_label.setAlignment(Qt.AlignTop | Qt.AlignRight)
        QVBoxLayout(self.details).addWidget(self.details_label)

        body = QHBoxLayout()
        body.addWidget(self.grid_host, 1)
        body.addWidget(self.details)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(bar)
        #layout.addLayout(legend)
        layout.addLayout(body, 1)
        layout.addLayout(legend)
        ctx.changed.connect(self.refresh)
        self.refresh()

    def _move(self, direction: int) -> None:
        self.anchor = shift_anchor(self.anchor, self.mode, direction)
        self.refresh()

    def _today(self) -> None:
        self.anchor = self.ctx.today()
        self.refresh()

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.refresh()

    def refresh(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        today = self.ctx.today()
        days = visible_days(self.anchor, self.mode)
        if self.mode == "month":
            self.heading.setText(f"{MONTH_NAMES[self.anchor.month]} {self.anchor.year}")
        else:
            self.heading.setText(f"שבוע {days[0].strftime('%d/%m')} – {days[-1].strftime('%d/%m/%Y')}")
        for c, name in enumerate(DAY_NAMES):
            head = QLabel(name)
            head.setAlignment(Qt.AlignCenter)
            head.setStyleSheet("font-weight: 600; background: #eaeef5; padding: 4px;")
            self.grid.addWidget(head, 0, c)
        events = {}
        if self.ctx.service and self.ctx.loaded:
            for e in self.ctx.service.calendar_events(today):
                events.setdefault(e.day, []).append(e)
        for i, d in enumerate(days):
            self.grid.addWidget(self._day_cell(d, events.get(d, []), today), 1 + i // 7, i % 7)
        for r in range(1, 1 + len(days) // 7):
            self.grid.setRowStretch(r, 1)

    def _day_cell(self, d: date, events: list[CalendarEvent], today: date) -> QFrame:
        cell = QFrame()
        outside = self.mode == "month" and d.month != self.anchor.month
        bg = "#eef3fb" if d == today else ("#f0f0f0" if outside else "white")
        border = f"2px solid {theme.BLUE}" if d == today else "1px solid #dde3ec"
        cell.setStyleSheet(f"QFrame {{ background: {bg}; border: {border}; }}")
        lay = QVBoxLayout(cell)
        lay.setContentsMargins(3, 3, 3, 3)
        num = QLabel(str(d.day))
        num.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        num.setStyleSheet("border: none; font-weight: 600;" + (" color: #999;" if outside else ""))
        lay.addWidget(num)
        for e in events:
            color = theme.EVENT_COLORS[e.kind.value]
            short = e.label.split(" – ")[0] if self.mode == "month" else e.label
            b = QPushButton(short)
            b.setLayoutDirection(Qt.RightToLeft)
            b.setStyleSheet(f"background: {color}; color: white; border: none; padding: 2px 4px; "
                            "text-align: right; font-size: 9pt;")
            b.setToolTip(e.label)
            b.clicked.connect(lambda _=False, key=e.task_key: self.show_task(key))
            lay.addWidget(b)
        lay.addStretch(1)
        return cell

    def show_task(self, key: str) -> None:
        svc = self.ctx.service
        t = svc.get(key) if svc else None
        if t is None:
            return
        days = t.days_left(self.ctx.today())
        left = "" if days is None else (f"{days} ימים ליעד" if days >= 0 else f"באיחור של {-days} ימים")
        self.details_label.setTextFormat(Qt.RichText)
        self.details_label.setText(
            "<div dir='rtl' style='text-align:right'>"
            f"<h3 dir='rtl' align='right'>{t.subject}</h3>"
            f"<p dir='rtl' align='right'><b>תיאור:</b> {t.title}{(' – ' + t.notes) if t.notes else ''}</p>"
            f"<p dir='rtl' align='right'><b>סוג:</b> {t.task_type}</p>"
            f"<p dir='rtl' align='right'><b>יעד:</b> {iso(t.deadline.strftime('%d/%m/%Y')) if t.deadline else '—'}"
            f"{(' · ' + left) if left else ''}</p>"
            f"<p dir='rtl' align='right'><b>עדיפות:</b> {t.priority}</p>"
            f"<p dir='rtl' align='right'><b>קושי:</b> {t.difficulty}</p>"
            f"<p dir='rtl' align='right'><b>התקדמות:</b> {iso(f'{t.completed_exercises}/{t.total_exercises}')} "
            f"· {iso(f'{round(t.progress * 100)}%')}</p>"
            f"<p dir='rtl' align='right'><b>הוגש:</b> {'כן' if t.submitted else 'לא'}</p></div>")

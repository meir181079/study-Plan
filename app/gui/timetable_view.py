"""Weekly school timetable (Sunday-Thursday) with per-day study availability."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from app.gui.app_context import AppContext
from app.models.timetable import DAY_NAMES
from app.services import workload_calculator as wc
from app.gui.dashboard import format_minutes


class TimetableView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        title = QLabel("מערכת שעות")
        title.setObjectName("title")
        self.table = QTableWidget(0, 8)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)
        ctx.changed.connect(self.refresh)
        ctx.settings_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        tt = self.ctx.service.timetable if self.ctx.service else None
        headers = ["שעות"] + DAY_NAMES[:7]
        for col, text in enumerate(headers):
            item = QTableWidgetItem(text)
            if tt and col < len(tt.header_colors) and tt.header_colors[col]:
                item.setBackground(QColor(tt.header_colors[col]))
            self.table.setHorizontalHeaderItem(col, item)
        if tt is None or not tt.slots:
            self.table.setRowCount(0)
            self.summary.setText("לא נמצאה מערכת שעות בקובץ")
            return
        self.table.setRowCount(len(tt.slots))
        for r, (slot, row) in enumerate(zip(tt.slots, tt.cells)):
            label = QTableWidgetItem(f"\u2066{slot.start:%H:%M}–{slot.end:%H:%M}\u2069")
            label.setTextAlignment(Qt.AlignCenter)
            if slot.fill_color:
                label.setBackground(QColor(slot.fill_color))
            self.table.setItem(r, 0, label)
            for d, cell in enumerate(row):
                item = QTableWidgetItem(cell.subject)
                item.setTextAlignment(Qt.AlignCenter)
                if cell.fill_color:
                    item.setBackground(QColor(cell.fill_color))
                self.table.setItem(r, d + 1, item)
        parts = []
        for d in range(7):
            end = tt.last_activity_end(d)
            idx_date = self._next_date_for(d)
            avail = wc.study_minutes_for_day(idx_date, self.ctx.settings)
            #if end is None:
            #    parts.append(
            #        f"{DAY_NAMES[d]}: אין פעילות במערכת · זמן לימוד מוגדר {format_minutes(avail)}"
            #    )
            #    continue
            #parts.append(f"{DAY_NAMES[d]}: סיום לימודים \u2066{end:%H:%M}\u2069 · זמן לימוד מוגדר {format_minutes(avail)}")
        self.summary.setText("\n".join(parts))

    def _next_date_for(self, day_index: int):
        from datetime import timedelta
        from app.models.timetable import weekday_index
        today = self.ctx.today()
        return today + timedelta(days=(day_index - weekday_index(today)) % 7)

"""Main window: right-hand navigation sidebar and stacked views."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QListWidget, QMainWindow, QStackedWidget, QVBoxLayout, QWidget,
)

from app.gui.app_context import AppContext
from app.gui.calendar_view import CalendarView
from app.gui.charts_view import ChartsView
from app.gui.dashboard import DashboardView
from app.gui.settings_view import SettingsView
from app.gui.study_plan_view import StudyPlanView
from app.gui.tasks_view import TasksView
from app.gui.timetable_view import TimetableView

BANNER_STYLES = {"info": "banner", "warn": "banner", "error": "bannerError", "ok": "bannerOk"}


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle("מתכנן לימודים")
        self.resize(1280, 800)
        self.setMinimumSize(900, 600)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(190)
        self.stack = QStackedWidget()
        self.views: dict[str, QWidget] = {}
        for label, cls in [("לוח בקרה", DashboardView), ("משימות", TasksView), ("לוח שנה", CalendarView),
                           ("מערכת שעות", TimetableView), ("תוכנית לימוד", StudyPlanView),
                           ("גרפי עומס", ChartsView), ("הגדרות", SettingsView)]:
            view = cls(ctx)
            self.views[label] = view
            self.stack.addWidget(view)
            self.sidebar.addItem(label)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        self.banner = QLabel("")
        self.banner.setVisible(False)
        self.banner.setWordWrap(True)
        self.banner.setTextInteractionFlags(Qt.TextSelectableByMouse)

        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.sidebar)
        body = QVBoxLayout()
        body.setContentsMargins(16, 12, 16, 12)
        body.addWidget(self.banner)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        self.setCentralWidget(central)

        ctx.message.connect(self.show_message)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._auto_refresh)
        ctx.settings_changed.connect(self._restart_timer)
        self._restart_timer()

    def show_message(self, level: str, text: str) -> None:
        self.banner.setObjectName(BANNER_STYLES.get(level, "banner"))
        self.banner.setStyleSheet("")  # force style re-polish after objectName change
        self.banner.setText(text)
        self.banner.setVisible(bool(text))
        self.style().unpolish(self.banner)
        self.style().polish(self.banner)

    def _restart_timer(self) -> None:
        secs = self.ctx.settings.auto_refresh_seconds
        self.timer.stop()
        if secs > 0:
            self.timer.start(secs * 1000)

    def _auto_refresh(self) -> None:
        """Reload on external change unless the user has unsaved edits."""
        if not self.ctx.has_external_changes():
            return
        tasks_view = self.views["משימות"]
        if getattr(tasks_view, "pending", None):
            self.show_message("warn", "הקובץ שונה מחוץ ליישום. שמור או בטל את השינויים ואז רענן.")
            return
        self.ctx.reload()

    def prompt_for_workbook(self) -> bool:
        f, _ = QFileDialog.getOpenFileName(self, "בחר קובץ אקסל", "", "Excel (*.xlsx)")
        return bool(f) and self.ctx.set_workbook(__import__("pathlib").Path(f))

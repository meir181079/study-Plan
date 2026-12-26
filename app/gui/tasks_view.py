"""Tasks screen: filterable table with progress updates and task creation."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.gui import theme
from app.gui.app_context import AppContext
from app.models.task import Task
from app.services.excel_repository import NewTask, TaskUpdate
from app.services.task_service import TaskFilter

HEADERS = ["מקצוע", "סוג", "משימה", "יעד", "קושי", "עדיפות", "סה\"כ", "בוצעו", "התקדמות", "הוגש"]
COL_DEADLINE, COL_DONE, COL_PROGRESS, COL_SUBMITTED = 3, 7, 8, 9
ALL = "הכל"
DEADLINE_RANGES = ["הכל", "באיחור", "היום", "7 ימים קרובים", "30 ימים קרובים"]
SUBMIT_FILTERS = ["הכל", "הוגש", "לא הוגש"]


class NewTaskDialog(QDialog):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("הוספת משימה")
        self.setMinimumWidth(420)

        service = ctx.service
        self.subject = QComboBox()
        self.subject.setEditable(True)
        self.subject.addItems(service.subjects() if service else [])
        self.task_type = QComboBox()
        self.task_type.setEditable(True)
        self.task_type.addItems(service.task_types() if service else [])
        self.title_edit = QLineEdit()
        self.notes_edit = QLineEdit()
        self.difficulty = QComboBox()
        self.difficulty.addItems(["קל", "בינוני", "קשה"])
        self.priority = QComboBox()
        self.priority.addItems(["בינונית", "גבוהה", "נמוכה"])
        self.total = QSpinBox()
        self.total.setRange(0, 1_000_000)
        self.completed = QSpinBox()
        self.completed.setRange(0, 0)
        self.total.valueChanged.connect(lambda value: self.completed.setMaximum(value))
        self.submitted = QCheckBox("הוגש")

        self.assigned_enabled, self.deadline_enabled = QCheckBox("יש תאריך"), QCheckBox("יש תאריך")
        self.deadline_enabled.setChecked(True)
        today = ctx.today()
        self.assigned_date = self._date_edit(today)
        self.deadline = self._date_edit(today)
        self.assigned_date.setEnabled(False)
        self.deadline.setEnabled(self.deadline_enabled.isChecked())
        self.assigned_enabled.toggled.connect(self.assigned_date.setEnabled)
        self.deadline_enabled.toggled.connect(self.deadline.setEnabled)

        form = QFormLayout()
        for label, widget in (("מקצוע", self.subject), ("סוג משימה", self.task_type),
                              ("משימה", self.title_edit), ("הערות", self.notes_edit),
                              ("רמת קושי", self.difficulty), ("עדיפות", self.priority),
                              ("תאריך קבלת המשימה", self._date_row(self.assigned_enabled, self.assigned_date)),
                              ("יעד", self._date_row(self.deadline_enabled, self.deadline)),
                              ("סה״כ תרגילים", self.total), ("בוצעו תרגילים", self.completed),
                              ("הגשה", self.submitted)):
            form.addRow(label, widget)

        self.error = QLabel("")
        self.error.setObjectName("bannerError")
        self.error.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

    @staticmethod
    def _date_edit(value: date) -> QDateEdit:
        edit = QDateEdit(QDate(value.year, value.month, value.day))
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("dd/MM/yyyy")
        return edit

    @staticmethod
    def _date_row(enabled: QCheckBox, edit: QDateEdit) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(enabled)
        layout.addWidget(edit, 1)
        return row

    def _accept_if_valid(self) -> None:
        if not self.subject.currentText().strip() or not self.title_edit.text().strip():
            self.error.setText("יש למלא מקצוע ושם משימה")
            return
        self.accept()

    @staticmethod
    def _as_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())

    def task(self) -> NewTask:
        return NewTask(
            subject=self.subject.currentText(),
            task_type=self.task_type.currentText(),
            title=self.title_edit.text(),
            notes=self.notes_edit.text(),
            difficulty=self.difficulty.currentText(),
            assigned_date=self._as_date(self.assigned_date.date()) if self.assigned_enabled.isChecked() else None,
            deadline=self._as_date(self.deadline.date()) if self.deadline_enabled.isChecked() else None,
            total=self.total.value(),
            completed=self.completed.value(),
            submitted=self.submitted.isChecked(),
            priority=self.priority.currentText(),
        )


class TasksView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.pending: dict[str, tuple[int, bool]] = {}
        self.ascending = True
        self._building = False

        title = QLabel("משימות")
        title.setObjectName("title")
        self.subject_cb, self.type_cb = QComboBox(), QComboBox()
        self.priority_cb = QComboBox()
        self.priority_cb.addItems([ALL, "גבוהה", "בינונית", "נמוכה"])
        self.submit_cb = QComboBox()
        self.submit_cb.addItems(SUBMIT_FILTERS)
        self.deadline_cb = QComboBox()
        self.deadline_cb.addItems(DEADLINE_RANGES)
        filters = QHBoxLayout()
        for text, w in (("מקצוע", self.subject_cb), ("סוג", self.type_cb), ("עדיפות", self.priority_cb),
                        ("הגשה", self.submit_cb), ("יעד", self.deadline_cb)):
            filters.addWidget(QLabel(text))
            filters.addWidget(w)
            w.currentIndexChanged.connect(self.rebuild)
        self.sort_btn = QPushButton("מיון לפי יעד ↑")
        self.sort_btn.clicked.connect(self._toggle_sort)
        filters.addWidget(self.sort_btn)
        filters.addStretch(1)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(80)
        self.table.setTextElideMode(Qt.ElideNone)

        self.save_btn = QPushButton("שמור")
        self.save_btn.setObjectName("primary")
        self.add_btn = QPushButton("הוסף משימה")
        self.cancel_btn = QPushButton("בטל")
        self.refresh_btn = QPushButton("רענן מאקסל")
        self.status = QLabel("")
        self.save_btn.clicked.connect(self.save)
        self.add_btn.clicked.connect(self.add_task)
        self.cancel_btn.clicked.connect(self.cancel)
        self.refresh_btn.clicked.connect(self.refresh_clicked)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_btn)
        buttons.addWidget(self.save_btn)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.refresh_btn)
        buttons.addWidget(self.status, 1)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)

        ctx.changed.connect(self.on_data_changed)
        self._fill_filter_choices()
        self.rebuild()

    # ----- data ---------------------------------------------------------
    def _fill_filter_choices(self) -> None:
        self._building = True
        for cb, values in ((self.subject_cb, self.ctx.service.subjects() if self.ctx.service else []),
                           (self.type_cb, self.ctx.service.task_types() if self.ctx.service else [])):
            current = cb.currentText()
            cb.clear()
            cb.addItems([ALL] + values)
            idx = cb.findText(current)
            cb.setCurrentIndex(max(0, idx))
        self._building = False

    def on_data_changed(self) -> None:
        self.pending.clear()
        self._fill_filter_choices()
        self.rebuild()

    def current_filter(self) -> TaskFilter:
        today = self.ctx.today()
        flt = TaskFilter()
        if self.subject_cb.currentText() not in ("", ALL):
            flt.subject = self.subject_cb.currentText()
        if self.type_cb.currentText() not in ("", ALL):
            flt.task_type = self.type_cb.currentText()
        if self.priority_cb.currentText() != ALL:
            flt.priority = self.priority_cb.currentText()
        if self.submit_cb.currentIndex() == 1:
            flt.submitted = True
        elif self.submit_cb.currentIndex() == 2:
            flt.submitted = False
        rng = self.deadline_cb.currentText()
        if rng == "באיחור":
            flt.deadline_to = today - timedelta(days=1)
            flt.submitted = False
        elif rng == "היום":
            flt.deadline_from = flt.deadline_to = today
        elif rng == "7 ימים קרובים":
            flt.deadline_from, flt.deadline_to = today, today + timedelta(days=7)
        elif rng == "30 ימים קרובים":
            flt.deadline_from, flt.deadline_to = today, today + timedelta(days=30)
        return flt

    def _toggle_sort(self) -> None:
        self.ascending = not self.ascending
        self.sort_btn.setText("מיון לפי יעד ↑" if self.ascending else "מיון לפי יעד ↓")
        self.rebuild()

    # ----- table --------------------------------------------------------
    def rebuild(self) -> None:
        if self._building:
            return
        svc = self.ctx.service
        tasks = svc.filtered(self.current_filter()) if svc else []
        if not self.ascending:
            tasks = list(reversed(tasks))
        today = self.ctx.today()
        self.table.setRowCount(0)
        self.table.setRowCount(len(tasks))
        for r, t in enumerate(tasks):
            self._fill_row(r, t, today)
        self._update_buttons()

    def _fill_row(self, r: int, t: Task, today) -> None:
        done, submitted = self.pending.get(t.key, (t.completed_exercises, t.submitted))
        days = t.days_left(today)
        texts = [t.subject, t.task_type, t.title + (f"  ({t.notes})" if t.notes else ""),
                 t.deadline.strftime("%d/%m/%Y") if t.deadline else "—", t.difficulty,
                 t.priority, str(t.total_exercises)]
        for c, text in enumerate(texts):
            item = QTableWidgetItem(text)
            item.setData(Qt.UserRole, t.key)
            if t.warnings:
                item.setToolTip("; ".join(t.warnings))
            self.table.setItem(r, c, item)
        color = theme.deadline_color(days, submitted)
        dl = self.table.item(r, COL_DEADLINE)
        dl.setForeground(Qt.GlobalColor.white)
        dl.setBackground(self._qcolor(color))
        if days is not None and not submitted:
            dl.setToolTip(f"{days} ימים ליעד" if days >= 0 else f"באיחור של {-days} ימים")

        spin = QSpinBox()
        spin.setRange(0, max(0, t.total_exercises))
        spin.setValue(min(done, t.total_exercises))
        spin.setAlignment(Qt.AlignCenter)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(round(100 * min(done, t.total_exercises) / t.total_exercises) if t.total_exercises else 0)
        check = QCheckBox("כן")
        check.setChecked(submitted)
        spin.valueChanged.connect(lambda _v, k=t.key, s=spin, c=check, b=bar, tot=t.total_exercises:
                                  self._edited(k, s, c, b, tot))
        check.toggled.connect(lambda _v, k=t.key, s=spin, c=check, b=bar, tot=t.total_exercises:
                              self._edited(k, s, c, b, tot))
        self.table.setCellWidget(r, COL_DONE, spin)
        self.table.setCellWidget(r, COL_PROGRESS, bar)
        self.table.setCellWidget(r, COL_SUBMITTED, check)

    @staticmethod
    def _qcolor(hex_color: str):
        from PySide6.QtGui import QColor
        return QColor(hex_color)

    def _edited(self, key: str, spin: QSpinBox, check: QCheckBox, bar: QProgressBar, total: int) -> None:
        bar.setValue(round(100 * spin.value() / total) if total else 0)
        original = self.ctx.service.get(key)
        state = (spin.value(), check.isChecked())
        if original and state == (original.completed_exercises, original.submitted):
            self.pending.pop(key, None)
        else:
            self.pending[key] = state
        self._update_buttons()

    def _update_buttons(self) -> None:
        dirty = bool(self.pending)
        self.save_btn.setEnabled(dirty)
        self.cancel_btn.setEnabled(dirty)
        self.status.setText(f"{len(self.pending)} שינויים שלא נשמרו" if dirty else "")

    # ----- actions ------------------------------------------------------
    def save(self) -> None:
        updates = []
        for key, (done, submitted) in self.pending.items():
            updates.append(TaskUpdate(key, completed=done, submitted=submitted))
        if self.ctx.save_updates(updates):
            self.pending.clear()

    def add_task(self) -> None:
        if self.pending:
            self.ctx.message.emit("warn", "יש שינויים שלא נשמרו – שמור או בטל לפני הוספת משימה")
            return
        dialog = NewTaskDialog(self.ctx, self)
        if dialog.exec() == QDialog.Accepted:
            self.ctx.add_task(dialog.task())

    def cancel(self) -> None:
        self.pending.clear()
        self.rebuild()

    def refresh_clicked(self) -> None:
        if self.pending:
            self.ctx.message.emit("warn", "יש שינויים שלא נשמרו – שמור או בטל לפני רענון")
            return
        self.ctx.reload()

"""Settings screen. Saving settings never modifies the workbook."""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtWidgets import (
    QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from app.gui.app_context import AppContext

INT_FIELDS = [
    ("study_sunday_minutes", "זמן לימוד ביום ראשון (דקות)", 0, 1440),
    ("study_monday_minutes", "זמן לימוד ביום שני (דקות)", 0, 1440),
    ("study_tuesday_minutes", "זמן לימוד ביום שלישי (דקות)", 0, 1440),
    ("study_wednesday_minutes", "זמן לימוד ביום רביעי (דקות)", 0, 1440),
    ("study_thursday_minutes", "זמן לימוד ביום חמישי (דקות)", 0, 1440),
    ("study_friday_minutes", "זמן לימוד ביום שישי (דקות)", 0, 1440),
    ("study_saturday_minutes", "זמן לימוד ביום שבת (דקות)", 0, 1440),
    ("minutes_per_exercise", "דקות לתרגיל", 1, 600),
    ("single_task_minutes", "דקות למשימה בודדת", 1, 1440),
    ("exam_prep_minutes", "זמן הכנה למבחן (דקות)", 1, 3000),
    ("bagrut_prep_minutes", "זמן הכנה לבגרות (דקות)", 1, 3000),
    ("exam_min_exercises", "מספר תרגילים מינימלי להתייחסות כתרגילים אמיתיים במבחן", 1, 100),
    ("auto_refresh_seconds", "מרווח רענון אוטומטי (שניות, 0 = כבוי)", 0, 86400),
    ("max_backups", "מספר גיבויים לשמירה", 1, 200),
]


class SettingsView(QWidget):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        title = QLabel("הגדרות")
        title.setObjectName("title")
        self.form = QFormLayout()
        self.path_edit = QLineEdit()
        browse = QPushButton("עיון...")
        browse.clicked.connect(self._browse_excel)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        self.form.addRow("קובץ אקסל", row)
        self.backup_edit = QLineEdit()
        browse_b = QPushButton("עיון...")
        browse_b.clicked.connect(self._browse_backup)
        brow = QHBoxLayout()
        brow.addWidget(self.backup_edit, 1)
        brow.addWidget(browse_b)
        self.form.addRow("תיקיית גיבויים (ריק = ברירת מחדל)", brow)
        self.spins: dict[str, QSpinBox] = {}
        for name, label, lo, hi in INT_FIELDS:
            sp = QSpinBox()
            sp.setRange(lo, hi)
            self.spins[name] = sp
            self.form.addRow(label, sp)
        self.mult: dict[str, QDoubleSpinBox] = {}
        self.mult_box = QFormLayout()
        self.form.addRow(QLabel("מכפילי קושי"))
        self.errors = QLabel("")
        self.errors.setWordWrap(True)
        self.errors.setStyleSheet("color:#d32f2f;")
        save = QPushButton("שמור הגדרות")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        reset = QPushButton("בטל שינויים")
        reset.clicked.connect(self._load)
        btns = QHBoxLayout()
        btns.addWidget(save)
        btns.addWidget(reset)
        btns.addStretch(1)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.addLayout(self.form)
        il.addLayout(self.mult_box)
        il.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.errors)
        layout.addLayout(btns)
        self._load()

    def _load(self) -> None:
        s = self.ctx.settings
        self.path_edit.setText(s.excel_path)
        self.backup_edit.setText(s.backup_dir)
        for name, sp in self.spins.items():
            sp.setValue(int(getattr(s, name)))
        while self.mult_box.rowCount():
            self.mult_box.removeRow(0)
        self.mult = {}
        for k, v in s.difficulty_multipliers.items():
            d = QDoubleSpinBox()
            d.setRange(0.1, 10.0)
            d.setSingleStep(0.05)
            d.setValue(float(v))
            self.mult[k] = d
            self.mult_box.addRow(f"קושי: {k}", d)
        self.errors.setText("")

    def _browse_excel(self) -> None:
        start = str(Path(self.path_edit.text()).parent) if self.path_edit.text() else ""
        f, _ = QFileDialog.getOpenFileName(self, "בחר קובץ אקסל", start, "Excel (*.xlsx)")
        if f:
            self.path_edit.setText(f)

    def _browse_backup(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "בחר תיקיית גיבויים", self.backup_edit.text())
        if d:
            self.backup_edit.setText(d)

    def _save(self) -> None:
        new = copy.deepcopy(self.ctx.settings)
        new.excel_path = self.path_edit.text().strip()
        new.backup_dir = self.backup_edit.text().strip()
        for name, sp in self.spins.items():
            setattr(new, name, sp.value())
        new.difficulty_multipliers = {k: round(d.value(), 2) for k, d in self.mult.items()}
        errs = self.ctx.apply_settings(new)
        if errs:
            self.errors.setText("\n".join(errs))
        else:
            self.errors.setText("")
            self.ctx.message.emit("ok", "ההגדרות נשמרו (הקובץ לא שונה)")

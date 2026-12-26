"""Shared application context: service, settings and change notifications."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from app.services.excel_repository import ExcelRepository, NewTask, PlannerError, TaskUpdate
from app.services.task_service import TaskService
from app.utils.backup_manager import BackupManager
from app.utils.config_manager import ConfigManager, Settings, app_base_dir

log = logging.getLogger(__name__)


def discover_workbook() -> Optional[Path]:
    """Look for a workbook in data/ next to the app or its parent folder."""
    base = app_base_dir()
    for folder in (base / "data", base.parent / "data"):
        if folder.is_dir():
            files = [f for f in sorted(folder.glob("*.xlsx")) if not f.name.startswith("~$")]
            if files:
                return files[0]
    return None


class AppContext(QObject):
    """Owns settings and the TaskService; views connect to ``changed``."""

    changed = Signal()          # tasks (re)loaded or updated
    settings_changed = Signal()
    message = Signal(str, str)  # (level: info|warn|error|ok, text)

    def __init__(self, config: ConfigManager) -> None:
        super().__init__()
        self.config = config
        self.settings: Settings = config.load()
        self.service: Optional[TaskService] = None
        self.loaded = False
        self.today_override: Optional[date] = None
        if config.load_warning:
            self.pending_startup_message = ("warn", config.load_warning)
        else:
            self.pending_startup_message = None

    def today(self) -> date:
        return self.today_override or date.today()

    def backup_manager(self) -> BackupManager:
        folder = Path(self.settings.backup_dir) if self.settings.backup_dir else app_base_dir() / "backups"
        return BackupManager(folder, self.settings.max_backups)

    def set_workbook(self, path: Path) -> bool:
        self.settings.excel_path = str(path)
        self.config.save(self.settings)
        return self.reload()

    def reload(self) -> bool:
        """(Re)load the workbook. Returns False (and emits an error) on failure."""
        path = self.settings.excel_path
        if not path:
            found = discover_workbook()
            if found:
                self.settings.excel_path = str(found)
                path = str(found)
        if not path:
            self.loaded = False
            self.message.emit("error", "לא נבחר קובץ אקסל. בחר קובץ בהגדרות.")
            return False
        repo = ExcelRepository(Path(path), self.settings.column_map)
        self.service = TaskService(repo, self.settings, self.backup_manager())
        try:
            self.service.refresh()
        except PlannerError as exc:
            self.loaded = False
            self.service.tasks = []
            self.message.emit("error", str(exc))
            self.changed.emit()
            return False
        except Exception as exc:  # never crash on unexpected data problems
            log.exception("Unexpected load failure")
            self.loaded = False
            self.service.tasks = []
            self.message.emit("error", f"שגיאה לא צפויה בטעינת הקובץ: {exc}")
            self.changed.emit()
            return False
        self.loaded = True
        if self.service.warnings:
            self.message.emit("warn", "נמצאו הערות תקינות בקובץ (ראה לוג)")
            for w in self.service.warnings:
                log.warning(w)
        else:
            self.message.emit("info", "")
        self.changed.emit()
        return True

    def save_updates(self, updates: list[TaskUpdate]) -> bool:
        """Persist edits; on failure nothing is written and the error is shown."""
        if not self.service:
            return False
        try:
            self.service.save_changes(updates)
        except PlannerError as exc:
            self.message.emit("error", str(exc))
            return False
        except Exception as exc:
            log.exception("Unexpected save failure")
            self.message.emit("error", f"שגיאה לא צפויה בשמירה: {exc}")
            return False
        self.message.emit("ok", "השינויים נשמרו בקובץ האקסל")
        self.changed.emit()
        return True

    def add_task(self, task: NewTask) -> bool:
        """Create a task in the workbook and refresh all views."""
        if not self.service:
            return False
        try:
            self.service.add_task(task)
        except PlannerError as exc:
            self.message.emit("error", str(exc))
            return False
        except Exception as exc:
            log.exception("Unexpected task creation failure")
            self.message.emit("error", f"שגיאה לא צפויה בהוספת משימה: {exc}")
            return False
        self.message.emit("ok", "המשימה נוספה לקובץ האקסל")
        self.changed.emit()
        return True

    def has_external_changes(self) -> bool:
        return bool(self.service and self.loaded and self.service.repository.has_external_changes())

    def apply_settings(self, new: Settings) -> list[str]:
        errors = new.validate()
        if errors:
            return errors
        path_changed = new.excel_path != self.settings.excel_path
        self.settings = new
        self.config.save(new)
        if self.service:
            self.service.settings = new
        self.settings_changed.emit()
        if path_changed:
            self.reload()
        else:
            self.changed.emit()
        return []

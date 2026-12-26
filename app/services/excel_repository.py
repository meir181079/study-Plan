"""Excel access layer: read-only loading, structure validation (writes added later).

The workbook is the source of truth. Reading uses openpyxl on an in-memory copy of
the file so a snapshot (mtime/size/hash) always matches what was parsed.
"""
from __future__ import annotations

import colorsys
import hashlib
import io
import logging
import os
import re
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional
from xml.etree import ElementTree as ET

import openpyxl
from openpyxl.formula.translate import Translator
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.utils.datetime import from_excel, to_excel

from app.models.task import Task
from app.services.xlsx_patch import CellEdit, PatchError, patch_cells
from app.utils.backup_manager import BackupManager

log = logging.getLogger(__name__)

TASKS_SHEET = "משימות"
TIMETABLE_SHEET = "מערכת"
BAGRUT_SHEET = "מפת הבגרויות"
REQUIRED_SHEETS = (TASKS_SHEET, TIMETABLE_SHEET, BAGRUT_SHEET)

# field -> (default column letter, expected header text)
DEFAULT_COLUMNS: dict[str, tuple[str, str]] = {
    "number": ("A", "#"),
    "subject": ("B", "מקצוע"),
    "task_type": ("C", "סוג משימה"),
    "title": ("D", "משימה"),
    "notes": ("E", "הערות"),
    "difficulty": ("F", "רמת קושי"),
    "assigned": ("G", "תאריך קבלת המשימה"),
    "deadline": ("H", "יעד"),
    "total": ("I", 'סה"כ תרגילים'),
    "completed": ("J", "בוצעו תרגילים"),
    "days_left": ("K", "ימים ליעד"),
    "progress": ("L", "התקדמות"),
    "submitted": ("M", "הוגש?"),
    "priority": ("N", "עדיפות"),
}
OPTIONAL_EMPTY_HEADER = {"task_type"}  # spec: column C may have an empty header


class PlannerError(Exception):
    """Base class; ``str(e)`` is a Hebrew message suitable for the user."""


class WorkbookMissingError(PlannerError):
    pass


class WorkbookStructureError(PlannerError):
    pass


class WorkbookLockedError(PlannerError):
    pass


class ExternalModificationError(PlannerError):
    pass


class TaskValidationError(PlannerError):
    pass


class UnsafeWriteError(PlannerError):
    pass


def normalize_header(value: Any) -> str:
    """Normalize Hebrew header text (quote variants, whitespace) for comparison."""
    if value is None:
        return ""
    text = str(value).strip()
    for src in ("״", "”", "“", "''"):
        text = text.replace(src, '"')
    for src in ("׳", "’", "‘"):
        text = text.replace(src, "'")
    return re.sub(r"\s+", " ", text)


@dataclass(frozen=True)
class FileSnapshot:
    """Identity of the file contents at read time, used for conflict detection."""

    mtime_ns: int
    size: int
    sha256: str


@dataclass(frozen=True)
class TaskUpdate:
    """Requested change; ``None`` means leave that field untouched."""

    task_key: str
    completed: Optional[int] = None
    submitted: Optional[bool] = None


@dataclass(frozen=True)
class NewTask:
    subject: str
    task_type: str
    title: str
    notes: str
    difficulty: str
    assigned_date: Optional[date]
    deadline: Optional[date]
    total: int
    completed: int
    submitted: bool
    priority: str


@dataclass
class LoadResult:
    tasks: list[Task]
    warnings: list[str]
    snapshot: FileSnapshot
    columns: dict[str, str]
    header_row: int = 1


def _col_to_index(letter: str) -> int:
    return openpyxl.utils.column_index_from_string(letter)


def _to_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            converted = from_excel(value)
        except (OverflowError, ValueError):
            return None
        if isinstance(converted, datetime):
            return converted.date()
        if isinstance(converted, date):
            return converted
    if isinstance(value, str):
        for fmt in ("%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                continue
    return None


def _to_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if float(value).is_integer():
            return int(value)
        return None
    if isinstance(value, str) and value.strip():
        try:
            f = float(value.strip())
        except ValueError:
            return None
        return int(f) if f.is_integer() else None
    return None


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _theme_palette(workbook: openpyxl.Workbook) -> list[str]:
    if not workbook.loaded_theme:
        return []
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    root = ET.fromstring(workbook.loaded_theme)
    scheme = root.find(f".//{ns}clrScheme")
    if scheme is None:
        return []
    by_name = {
        definition.tag.rsplit("}", 1)[-1]: definition
        for definition in list(scheme)
    }
    palette = []
    order = (
        "lt1", "dk1", "lt2", "dk2", "accent1", "accent2",
        "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink",
    )
    for name in order:
        definition = by_name.get(name)
        if definition is None:
            palette.append("")
            continue
        children = list(definition)
        if not children:
            palette.append("")
            continue
        color = children[0]
        palette.append(color.get("lastClr", color.get("val", "")))
    return palette


def _fill_hex(color: Any, theme: list[str]) -> Optional[str]:
    rgb: Optional[str] = None
    if color.type == "rgb" and color.rgb:
        rgb = color.rgb[-6:]
    elif color.type == "indexed" and color.indexed is not None:
        index = color.indexed
        if 0 <= index < len(COLOR_INDEX):
            rgb = COLOR_INDEX[index][-6:]
    elif color.type == "theme" and color.theme is not None and color.theme < len(theme):
        rgb = theme[color.theme][-6:]
    if not rgb or not re.fullmatch(r"[0-9A-Fa-f]{6}", rgb):
        return None

    tint = color.tint or 0
    if tint:
        red, green, blue = (int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
        hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
        if tint < 0:
            lightness *= 1 + tint
        else:
            lightness += (1 - lightness) * tint
        channels = colorsys.hls_to_rgb(hue, lightness, saturation)
        rgb = "".join(f"{round(channel * 255):02X}" for channel in channels)
    return f"#{rgb.upper()}"


def _cell_fill_hex(cell: Any, theme: list[str]) -> Optional[str]:
    fill = cell.fill
    if fill.fill_type == "gradient" and fill.stop:
        return _fill_hex(fill.stop[0].color, theme)
    if fill.fill_type:
        return _fill_hex(fill.fgColor, theme)
    return None


class ExcelRepository:
    """Loads tasks and sheet contents from the planner workbook."""

    def __init__(self, path: Path, column_overrides: Optional[dict[str, str]] = None) -> None:
        self.path = Path(path)
        self.column_overrides = column_overrides or {}
        self.snapshot: Optional[FileSnapshot] = None
        self._cols: dict[str, str] = {}
        self._last_loaded: Optional[LoadResult] = None

    # ----- file helpers
    def _read_bytes(self) -> tuple[bytes, FileSnapshot]:
        if not self.path.exists():
            raise WorkbookMissingError(f"קובץ האקסל לא נמצא: {self.path}")
        try:
            data = self.path.read_bytes()
            st = self.path.stat()
        except PermissionError as exc:
            raise WorkbookLockedError(
                "לא ניתן לקרוא את קובץ האקסל (ייתכן שהוא נעול). סגור אותו ונסה שוב."
            ) from exc
        except OSError as exc:
            raise WorkbookMissingError(f"שגיאה בקריאת קובץ האקסל: {exc}") from exc
        return data, FileSnapshot(st.st_mtime_ns, st.st_size, hashlib.sha256(data).hexdigest())

    def current_snapshot(self) -> FileSnapshot:
        """Snapshot of the file as it is on disk right now."""
        return self._read_bytes()[1]

    def has_external_changes(self) -> bool:
        """True if the file on disk differs from the last loaded snapshot."""
        if self.snapshot is None:
            return False
        try:
            return self.current_snapshot().sha256 != self.snapshot.sha256
        except PlannerError:
            return True

    def _open(self, data: bytes) -> openpyxl.Workbook:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return openpyxl.load_workbook(io.BytesIO(data))
        except Exception as exc:  # corrupted zip, bad xml, ...
            raise WorkbookStructureError(f"קובץ האקסל פגום או אינו תקין: {exc}") from exc

    # ----- structure ----------------------------------------------------
    def resolve_columns(self, ws: Any) -> dict[str, str]:
        """Map field -> column letter, validating headers (row 1).

        Order of resolution: user override, default letter if its header matches,
        else search the header row for the expected text.
        """
        headers = {
            c.column_letter: normalize_header(c.value) for c in ws[1] if c.column_letter
        }
        resolved: dict[str, str] = {}
        problems: list[str] = []
        for fld, (letter, expected) in DEFAULT_COLUMNS.items():
            letter = self.column_overrides.get(fld, letter)
            exp = normalize_header(expected)
            actual = headers.get(letter, "")
            if actual == exp or (fld in OPTIONAL_EMPTY_HEADER and actual == ""):
                resolved[fld] = letter
                continue
            found = [l for l, h in headers.items() if h == exp]
            if found and found[0] not in resolved.values():
                resolved[fld] = found[0]
            else:
                problems.append(f"עמודה '{expected}' לא נמצאה (בעמודה {letter} נמצא '{actual}')")
        if problems:
            raise WorkbookStructureError("מבנה גיליון המשימות אינו תקין: " + "; ".join(problems))
        if len(set(resolved.values())) != len(resolved):
            raise WorkbookStructureError("מיפוי העמודות מכיל עמודות כפולות")
        return resolved

    def validate_sheets(self, wb: openpyxl.Workbook) -> None:
        missing = [s for s in REQUIRED_SHEETS if s not in wb.sheetnames]
        if missing:
            raise WorkbookStructureError("חסרים גיליונות בקובץ: " + ", ".join(missing))

    # ----- loading ------------------------------------------------------
    def load_tasks(self) -> LoadResult:
        """Read and validate every task. Never writes to the workbook."""
        data, snap = self._read_bytes()
        wb = self._open(data)
        self.validate_sheets(wb)
        ws = wb[TASKS_SHEET]
        cols = self.resolve_columns(ws)
        warnings_list: list[str] = []
        tasks: list[Task] = []
        for row in range(2, ws.max_row + 1):
            def cell(fld: str) -> Any:
                return ws[f"{cols[fld]}{row}"].value

            if all(ws[f"{l}{row}"].value in (None, "") for l in cols.values()):
                continue
            task = self._parse_row(row, cell)
            if task is None:
                warnings_list.append(f"שורה {row}: חסרים מקצוע ומשימה – השורה דולגה")
                continue
            for w in task.warnings:
                warnings_list.append(f"שורה {row}: {w}")
            tasks.append(task)
        self._check_duplicates(tasks, warnings_list)
        self.snapshot = snap
        log.info("Loaded %d tasks from %s", len(tasks), self.path)
        return LoadResult(tasks, warnings_list, snap, cols)

    def _parse_row(self, row: int, cell: Any) -> Optional[Task]:
        warns: list[str] = []
        subject = _text(cell("subject"))
        title = _text(cell("title"))
        if not subject and not title:
            return None
        number = _to_int(cell("number"))
        if number is None and _text(cell("number")):
            warns.append("מספר משימה אינו תקין")
        deadline = _to_date(cell("deadline"))
        if deadline is None:
            warns.append("תאריך יעד חסר או לא תקין")
        assigned = _to_date(cell("assigned"))
        total = _to_int(cell("total"))
        if total is None or total < 0:
            warns.append("סה\"כ תרגילים אינו תקין – נספר כ-0")
            total = 0
        completed = _to_int(cell("completed"))
        if completed is None or completed < 0:
            if _text(cell("completed")):
                warns.append("מספר התרגילים שבוצעו אינו תקין – נספר כ-0")
            completed = 0
        if completed > total:
            warns.append("מספר התרגילים שבוצעו גדול מהסה\"כ")
        sub_raw = _text(cell("submitted"))
        if sub_raw not in ("", "כן", "לא"):
            warns.append(f"ערך הגשה לא מוכר: '{sub_raw}'")
        return Task(
            row=row, number=number, subject=subject,
            task_type=_text(cell("task_type")), title=title,
            notes=_text(cell("notes")), difficulty=_text(cell("difficulty")),
            assigned_date=assigned, deadline=deadline,
            total_exercises=total, completed_exercises=completed,
            submitted=(sub_raw == "כן"), priority=_text(cell("priority")),
            warnings=tuple(warns),
        )

    @staticmethod
    def _check_duplicates(tasks: list[Task], out: list[str]) -> None:
        """Column A repeats across blocks in the real file; rows stay the unique key."""
        seen: dict[tuple[str, Optional[int]], list[int]] = {}
        for t in tasks:
            seen.setdefault((t.task_type, t.number), []).append(t.row)
        for (ttype, num), rows in seen.items():
            if num is not None and len(rows) > 1:
                out.append(
                    f"מספר משימה {num} ({ttype}) מופיע בכמה שורות {rows}; "
                    "המערכת מזהה משימות לפי מספר שורה"
                )

    # ----- safe update --------------------------------------------------
    def apply_updates(
        self,
        updates: list["TaskUpdate"],
        backups: Optional[BackupManager] = None,
    ) -> LoadResult:
        """Write completed-exercise / submitted changes (columns J and M only).

        Steps: validate input -> refuse if Excel has the file open -> detect
        external changes -> re-verify structure and row identity -> backup ->
        patch XML -> verify nothing else changed -> atomic replace -> reload.
        """
        if self.snapshot is None:
            raise UnsafeWriteError("יש לטעון את הקובץ לפני עדכון")
        if self.has_external_changes():
            raise ExternalModificationError(
                "הקובץ שונה מחוץ לאפליקציה (למשל באקסל). לא נשמרו שינויים – רענן ונסה שוב."
            )
        current = self.load_tasks_for_validation()
        by_key = {t.key: t for t in current}
        edits: list[CellEdit] = []
        for upd in updates:
            task = by_key.get(upd.task_key)
            if task is None:
                raise TaskValidationError(f"המשימה {upd.task_key} לא נמצאה")
            if upd.completed is not None:
                if isinstance(upd.completed, bool) or not isinstance(upd.completed, int):
                    raise TaskValidationError("מספר התרגילים שבוצעו חייב להיות מספר שלם")
                if not 0 <= upd.completed <= task.total_exercises:
                    raise TaskValidationError(
                        f"מספר התרגילים שבוצעו חייב להיות בין 0 ל-{task.total_exercises} "
                        f"({task.subject}: {task.title})"
                    )
                if upd.completed != task.completed_exercises:
                    edits.append(CellEdit(task.row, self._cols["completed"], upd.completed))
            if upd.submitted is not None:
                if not isinstance(upd.submitted, bool):
                    raise TaskValidationError("ערך ההגשה חייב להיות כן או לא")
                if upd.submitted != task.submitted:
                    edits.append(CellEdit(task.row, self._cols["submitted"], "כן" if upd.submitted else "לא"))
        if not edits:
            return self.load_tasks()
        return self._commit_edits(edits, backups)

    def add_task(self, task: NewTask, backups: Optional[BackupManager] = None) -> LoadResult:
        """Append a task without rewriting unrelated workbook package parts."""
        if self.snapshot is None:
            raise UnsafeWriteError("יש לטעון את הקובץ לפני הוספת משימה")
        if self.has_external_changes():
            raise ExternalModificationError(
                "הקובץ שונה מחוץ לאפליקציה (למשל באקסל). לא נוספה משימה – רענן ונסה שוב."
            )
        if not all(isinstance(value, str) for value in (
            task.subject, task.task_type, task.title, task.notes, task.difficulty, task.priority,
        )):
            raise TaskValidationError("פרטי המשימה אינם תקינים")
        if not task.subject.strip() or not task.title.strip():
            raise TaskValidationError("יש למלא מקצוע ושם משימה")
        if not isinstance(task.total, int) or isinstance(task.total, bool) or task.total < 0:
            raise TaskValidationError("סה\"כ תרגילים חייב להיות מספר שלם שאינו שלילי")
        if (not isinstance(task.completed, int) or isinstance(task.completed, bool)
                or not 0 <= task.completed <= task.total):
            raise TaskValidationError("מספר התרגילים שבוצעו חייב להיות בין 0 לסה\"כ")
        if not isinstance(task.submitted, bool):
            raise TaskValidationError("ערך ההגשה חייב להיות כן או לא")
        if task.assigned_date is not None and not isinstance(task.assigned_date, date):
            raise TaskValidationError("תאריך קבלת המשימה אינו תקין")
        if task.deadline is not None and not isinstance(task.deadline, date):
            raise TaskValidationError("תאריך היעד אינו תקין")

        current = self.load_tasks_for_validation()
        data, snap = self._read_bytes()
        if snap.sha256 != self.snapshot.sha256:
            raise ExternalModificationError(
                "הקובץ שונה מחוץ לאפליקציה (למשל באקסל). לא נוספה משימה – רענן ונסה שוב."
            )
        wb = self._open(data)
        self.validate_sheets(wb)
        ws = wb[TASKS_SHEET]
        cols = self.resolve_columns(ws)
        row = ws.max_row + 1
        next_number = max((max(0, item.number or 0) for item in current), default=0) + 1
        values: dict[str, Union[int, float, str]] = {
            "number": next_number,
            "subject": task.subject.strip(),
            "task_type": task.task_type.strip(),
            "title": task.title.strip(),
            "notes": task.notes.strip(),
            "difficulty": task.difficulty.strip(),
            "assigned": to_excel(task.assigned_date, wb.epoch) if task.assigned_date else "",
            "deadline": to_excel(task.deadline, wb.epoch) if task.deadline else "",
            "total": task.total,
            "completed": task.completed,
            "submitted": "כן" if task.submitted else "לא",
            "priority": task.priority.strip(),
        }
        edits = [CellEdit(row, cols[field], value) for field, value in values.items()]
        for field in ("days_left", "progress"):
            col = cols[field]
            for source_row in range(ws.max_row, 1, -1):
                formula = ws[f"{col}{source_row}"].value
                if isinstance(formula, str) and formula.startswith("="):
                    translated = Translator(
                        formula, origin=f"{col}{source_row}"
                    ).translate_formula(f"{col}{row}")
                    edits.append(CellEdit(row, col, translated, formula=True))
                    break
        return self._commit_edits(edits, backups, allow_appended_rows=True)

    def _commit_edits(
        self,
        edits: list[CellEdit],
        backups: Optional[BackupManager] = None,
        allow_appended_rows: bool = False,
    ) -> LoadResult:
        self._guard_not_open_in_excel()
        data, snap = self._read_bytes()
        if self.snapshot is None or snap.sha256 != self.snapshot.sha256:
            raise ExternalModificationError(
                "הקובץ שונה מחוץ לאפליקציה (למשל באקסל). לא נשמרו שינויים – רענן ונסה שוב."
            )
        try:
            patched = patch_cells(data, TASKS_SHEET, edits)
        except PatchError as exc:
            raise UnsafeWriteError(f"לא ניתן לעדכן את הקובץ בבטחה: {exc}") from exc
        self._verify_only_edits_changed(data, patched, edits, allow_appended_rows)

        manager = backups or BackupManager(self.path.parent / "backups")
        try:
            manager.create(self.path)
        except OSError as exc:
            raise UnsafeWriteError(f"יצירת גיבוי נכשלה, השמירה בוטלה: {exc}") from exc

        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            tmp.write_bytes(patched)
            if self.current_snapshot().sha256 != self.snapshot.sha256:
                raise ExternalModificationError(
                    "הקובץ שונה בזמן השמירה. לא נשמרו שינויים – רענן ונסה שוב."
                )
            os.replace(tmp, self.path)
        except PermissionError as exc:
            raise WorkbookLockedError(
                "הקובץ נעול (פתוח באקסל?). סגור אותו ונסה שוב; לא נשמרו שינויים."
            ) from exc
        except OSError as exc:
            raise UnsafeWriteError(f"שמירת הקובץ נכשלה: {exc}") from exc
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        log.info("Updated %d cells in %s", len(edits), self.path)
        return self.load_tasks()

    def load_tasks_for_validation(self) -> list[Task]:
        """Load tasks without disturbing the stored snapshot."""
        saved = self.snapshot
        try:
            result = self.load_tasks()
            self._cols = result.columns
            self._last_loaded = result
            return result.tasks
        finally:
            self.snapshot = saved

    def _guard_not_open_in_excel(self) -> None:
        lock = self.path.with_name("~$" + self.path.name)
        if lock.exists():
            raise WorkbookLockedError(
                "הקובץ פתוח כעת באקסל. שמור וסגור אותו לפני עדכון מהאפליקציה "
                "כדי לא לדרוס שינויים שלא נשמרו."
            )

    def _verify_identity(self, data: bytes, edits: list[CellEdit]) -> None:
        """Row identity (A, B, D cells) must equal what the user saw."""
        wb = self._open(data)
        ws = wb[TASKS_SHEET]
        loaded = {t.row: t for t in self._last_loaded.tasks}
        for row in {e.row for e in edits}:
            t = loaded[row]
            got = (_text(ws[f"{self._cols['subject']}{row}"].value),
                   _text(ws[f"{self._cols['title']}{row}"].value),
                   _to_int(ws[f"{self._cols['number']}{row}"].value))
            if got != (t.subject, t.title, t.number):
                raise ExternalModificationError(f"שורה {row} השתנתה בקובץ. רענן ונסה שוב.")

    def _verify_only_edits_changed(
        self, before: bytes, after: bytes, edits: list[CellEdit], allow_appended_rows: bool = False,
    ) -> None:
        """Compare every cell of every sheet; only the edited cells may differ."""
        wb1, wb2 = self._open(before), self._open(after)
        if wb1.sheetnames != wb2.sheetnames:
            raise UnsafeWriteError("בדיקת שלמות נכשלה: רשימת הגיליונות השתנתה")
        edited = {(TASKS_SHEET, e.ref) for e in edits}
        for name in wb1.sheetnames:
            a, b = wb1[name], wb2[name]
            if a.dimensions != b.dimensions and not (
                allow_appended_rows and name == TASKS_SHEET
                and b.max_row >= a.max_row and b.max_column == a.max_column
            ):
                raise UnsafeWriteError(f"בדיקת שלמות נכשלה: ממדי '{name}' השתנו")
            for row in range(1, max(a.max_row, b.max_row) + 1):
                for col in range(1, max(a.max_column, b.max_column) + 1):
                    ca, cb = a.cell(row, col), b.cell(row, col)
                    if (name, ca.coordinate) in edited:
                        continue
                    if ca.value != cb.value or ca.style_id != cb.style_id:
                        raise UnsafeWriteError(
                            f"בדיקת שלמות נכשלה: התא {name}!{ca.coordinate} השתנה. השמירה בוטלה."
                        )

    def read_sheet_rows(self, sheet: str) -> list[list[Any]]:
        """Raw cell values of a sheet (used by the timetable parser)."""
        data, _ = self._read_bytes()
        wb = self._open(data)
        if sheet not in wb.sheetnames:
            raise WorkbookStructureError(f"הגיליון '{sheet}' חסר בקובץ")
        ws = wb[sheet]
        return [[c.value for c in r] for r in ws.iter_rows()]

    def read_sheet_rows_with_fills(
        self, sheet: str,
    ) -> tuple[list[list[Any]], list[list[Optional[str]]]]:
        """Read cell values and resolved fill colors from one worksheet."""
        data, _ = self._read_bytes()
        wb = self._open(data)
        if sheet not in wb.sheetnames:
            raise WorkbookStructureError(f"הגיליון '{sheet}' חסר בקובץ")
        ws = wb[sheet]
        theme = _theme_palette(wb)
        rows, fills = [], []
        for row in ws.iter_rows():
            rows.append([cell.value for cell in row])
            fills.append([_cell_fill_hex(cell, theme) for cell in row])
        return rows, fills

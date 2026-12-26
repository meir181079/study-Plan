# Student Study Planner (מתכנן לימודים)

Offline Windows desktop app (PySide6, Hebrew/RTL) that reads an existing Excel workbook of school tasks and plans study time.

## Run
```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```
The workbook is auto-discovered in `data\`; otherwise a file dialog opens. The path can be changed in Settings.

## Excel safety
- Only column J (בוצעו תרגילים) and M (הוגש?) can ever change; everything else is validated as untouched before saving.
- Writes patch the sheet XML directly (openpyxl would drop conditional-formatting extensions); all other package parts stay byte-identical. The workbook is marked to recalculate on open.
- Before writing: external-change check (mtime/size/hash), Excel lock-file check, timestamped backup (pruned to the configured maximum), atomic replace.
- Column A numbers repeat in the real workbook, so tasks are keyed by row (`R<row>`); duplicates only raise a warning.
- Study plans and charts are computed in Python and never written to Excel.
- Study capacity is configured in minutes for each weekday and does not depend on the timetable.

## Tests
```
.venv\Scripts\python -m pytest -q
```
Tests use temporary copies of the workbook (`data\*.xlsx` is never modified).

## Packaging
```
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller StudentStudyPlanner.spec
```
Produces `dist\StudentStudyPlanner\StudentStudyPlanner.exe`; settings live in `config\settings.json` beside the exe. If no workbook is found, the app asks the user to select one.

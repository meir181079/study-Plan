"""Shared fixtures. The real workbook is only ever copied, never modified."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _find_real_workbook() -> Path | None:
    for base in (ROOT / "data", ROOT.parent / "data"):
        files = sorted(base.glob("*.xlsx")) if base.exists() else []
        files = [f for f in files if not f.name.startswith("~$")]
        if files:
            return files[0]
    return None


@pytest.fixture(scope="session")
def real_workbook() -> Path:
    path = _find_real_workbook()
    if path is None:
        pytest.skip("real workbook not found")
    return path


@pytest.fixture()
def workbook_copy(real_workbook: Path, tmp_path: Path) -> Path:
    dest = tmp_path / "planner.xlsx"
    shutil.copy2(real_workbook, dest)
    return dest

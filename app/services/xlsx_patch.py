"""Surgical .xlsx cell patching.

openpyxl drops parts of the file it does not understand (e.g. x14 conditional
formatting extensions present in the real workbook), so saving through it would
silently damage the file. Instead, only the targeted ``<c>`` elements of one
worksheet part are rewritten; every other zip member is copied byte-for-byte.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from typing import Union
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from openpyxl.utils import column_index_from_string

NS_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class PatchError(Exception):
    """The workbook could not be patched safely."""


@dataclass(frozen=True)
class CellEdit:
    row: int
    column: str  # letter
    value: Union[int, float, str]
    formula: bool = False

    @property
    def ref(self) -> str:
        return f"{self.column}{self.row}"


def find_sheet_part(zf: zipfile.ZipFile, sheet_name: str) -> str:
    """Return the zip member path holding ``sheet_name``."""
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rid = None
    for sh in wb.iter(f"{NS_MAIN}sheet"):
        if sh.get("name") == sheet_name:
            rid = sh.get(f"{NS_REL}id")
    if rid is None:
        raise PatchError(f"הגיליון '{sheet_name}' לא נמצא")
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.iter(f"{NS_PKG_REL}Relationship"):
        if rel.get("Id") == rid:
            target = rel.get("Target", "")
            return target.lstrip("/") if target.startswith("/") else "xl/" + target
    raise PatchError("קשר הגיליון לא נמצא בקובץ")


def _new_cell(ref: str, attrs: str, value: Union[int, float, str], formula: bool = False) -> str:
    attrs = re.sub(r'\s+t="[^"]*"', "", attrs)
    if formula:
        return f'<c r="{ref}"{attrs}><f>{escape(str(value).lstrip("="))}</f></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{attrs}><v>{value}</v></c>'
    if isinstance(value, float):
        return f'<c r="{ref}"{attrs}><v>{value:.15g}</v></c>'
    return f'<c r="{ref}"{attrs} t="inlineStr"><is><t>{escape(value)}</t></is></c>'


def _patch_row(sheet_xml: str, edit: CellEdit) -> str:
    row_re = re.compile(
        rf'<row r="{edit.row}"(?P<attrs>[^>/]*)(?:/>|>(?P<body>.*?)</row>)', re.DOTALL
    )
    m = row_re.search(sheet_xml)
    if m is None:
        rows = [int(value) for value in re.findall(r'<row r="(\d+)"', sheet_xml)]
        if not rows or edit.row != max(rows) + 1:
            raise PatchError(f"לא ניתן להוסיף בבטחה את שורה {edit.row}")
        style = None
        for match in re.finditer(rf'<c r="{edit.column}\d+"(?P<attrs>[^>/]*)', sheet_xml):
            found = re.search(r'\s+s="(\d+)"', match.group("attrs"))
            if found:
                style = found.group(1)
        attrs = f' s="{style}"' if style else ""
        cell = _new_cell(edit.ref, attrs, edit.value, edit.formula)
        row_xml = f'<row r="{edit.row}">{cell}</row>'
        sheet_data_end = sheet_xml.find("</sheetData>")
        if sheet_data_end < 0:
            raise PatchError("לא ניתן למצוא את נתוני הגיליון")
        return sheet_xml[:sheet_data_end] + row_xml + sheet_xml[sheet_data_end:]
    body = m.group("body") or ""
    cell_re = re.compile(
        rf'<c r="{edit.ref}"(?P<attrs>[^>/]*)(?:/>|>(?P<inner>.*?)</c>)', re.DOTALL
    )
    cm = cell_re.search(body)
    if cm is not None:
        if "<f" in (cm.group("inner") or "") and not edit.formula:
            raise PatchError(f"התא {edit.ref} מכיל נוסחה ולא ניתן לשנותו")
        new_body = body[: cm.start()] + _new_cell(
            edit.ref, cm.group("attrs"), edit.value, edit.formula
        ) + body[cm.end():]
    else:
        style = None
        for match in re.finditer(rf'<c r="{edit.column}\d+"(?P<attrs>[^>/]*)', sheet_xml):
            found = re.search(r'\s+s="\d+"', match.group("attrs"))
            if found:
                style = found.group(0)
        new = _new_cell(edit.ref, style or "", edit.value, edit.formula)
        target = column_index_from_string(edit.column)
        pos = len(body)
        for c in re.finditer(r'<c r="([A-Z]+)\d+"', body):
            if column_index_from_string(c.group(1)) > target:
                pos = c.start()
                break
        new_body = body[:pos] + new + body[pos:]
    attrs = m.group("attrs")
    replacement = f'<row r="{edit.row}"{attrs}>{new_body}</row>'
    return sheet_xml[: m.start()] + replacement + sheet_xml[m.end():]


def patch_cells(source: bytes, sheet_name: str, edits: list[CellEdit], recalc_on_load: bool = True) -> bytes:
    """Return a new xlsx byte string with only ``edits`` applied to ``sheet_name``."""
    try:
        zin = zipfile.ZipFile(io.BytesIO(source))
    except zipfile.BadZipFile as exc:
        raise PatchError("קובץ האקסל פגום") from exc
    with zin:
        part = find_sheet_part(zin, sheet_name)
        xml = zin.read(part).decode("utf-8")
        for edit in edits:
            xml = _patch_row(xml, edit)
        if edits:
            highest_row = max(edit.row for edit in edits)
            dimension = re.search(r'<dimension ref="([^"]+)"', xml)
            if dimension:
                ref = dimension.group(1)
                bounds = ref.split(":")
                end = bounds[-1]
                end_match = re.fullmatch(r"([A-Z]+)(\d+)", end)
                if end_match and int(end_match.group(2)) < highest_row:
                    expanded = f"{end_match.group(1)}{highest_row}"
                    new_ref = f"{bounds[0]}:{expanded}" if len(bounds) > 1 else expanded
                    xml = xml[:dimension.start(1)] + new_ref + xml[dimension.end(1):]
        workbook_xml = zin.read("xl/workbook.xml").decode("utf-8")
        if recalc_on_load and "fullCalcOnLoad" not in workbook_xml:
            # Cached formula results (progress column) are stale after an edit.
            workbook_xml = re.sub(r"<calcPr\b", '<calcPr fullCalcOnLoad="1"', workbook_xml, count=1)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == part:
                    data = xml.encode("utf-8")
                elif info.filename == "xl/workbook.xml":
                    data = workbook_xml.encode("utf-8")
                zout.writestr(info, data, compress_type=info.compress_type)
        return out.getvalue()

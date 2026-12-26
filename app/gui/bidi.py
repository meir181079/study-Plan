"""Hebrew display helper for matplotlib.

Matplotlib >= 3.11 lays out right-to-left text itself, so text must be passed
through unchanged (reordering it would display it reversed). Older versions
need the string converted to visual order with python-bidi.
"""
from __future__ import annotations

import matplotlib


def _version_tuple(v: str) -> tuple[int, int]:
    parts = v.split(".")
    return int(parts[0]), int("".join(c for c in parts[1] if c.isdigit()) or 0)


NATIVE_BIDI = _version_tuple(matplotlib.__version__) >= (3, 11)

if not NATIVE_BIDI:
    from bidi import get_display as _get_display  # python-bidi


def hebrew(text: str) -> str:
    """Return ``text`` ready to be drawn by matplotlib."""
    if NATIVE_BIDI or not text:
        return text
    return _get_display(text)


def configure_fonts() -> None:
    """Prefer fonts with Hebrew glyphs."""
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = ["Segoe UI", "Arial", "Tahoma", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

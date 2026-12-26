"""Colors and global stylesheet shared by all views."""
from __future__ import annotations

RED = "#d32f2f"
YELLOW = "#F9F7C9"
BLUE = "#1976d2"
GREEN = "#94D585"
GRAY = "#757575"
BG = "#f5f7fa"
SIDEBAR = "#eaeef5" #"#1f2a44"
CARD = "#eaeef5" #"#ffffff"
TEXT = "#1f2a44"
WHITE = "#FFFFFF"
BLUE2 = "#2e3b5e"

def apply_light_palette(app) -> None:
    """Force Fusion + a light palette so a dark Windows theme cannot make text invisible."""
    from PySide6.QtGui import QColor, QPalette
    app.setStyle("Fusion")
    p = QPalette()
    for role, color in [
        (QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, "#ffffff"),
        (QPalette.AlternateBase, "#f0f2f6"), (QPalette.Text, TEXT), (QPalette.Button, "#ffffff"),
        (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, "#ffffff"), (QPalette.ToolTipText, TEXT),
        (QPalette.Highlight, BLUE), (QPalette.HighlightedText, "#ffffff"),
    ]:
        p.setColor(role, QColor(color))
    app.setPalette(p)

STYLESHEET = f"""
QWidget {{ font-family: "Segoe UI", "Arial"; font-size: 11pt; color: {TEXT}; }}
QTableWidget, QListWidget, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QDateEdit, QScrollArea {{ background: white; color: {TEXT}; }}
QTableWidget::item {{ color: {TEXT}; padding: 2px 6px; }}
QComboBox QAbstractItemView, QCalendarWidget QAbstractItemView {{ background: white; color: {TEXT}; selection-background-color: {BLUE}; selection-color: white; }}
QTabWidget::pane {{ border: 1px solid #dde3ec; }}
QTabBar::tab {{ padding: 6px 14px; background: #eaeef5; color: {TEXT}; }}
QTabBar::tab:selected {{ background: white; }}
QToolTip {{ color: {TEXT}; background: white; }}
QMainWindow, QStackedWidget > QWidget {{ background: {BG}; }}
QListWidget#sidebar {{ background: {SIDEBAR}; color: black; border: none; padding-top: 12px; outline: 0; }}
QListWidget#sidebar::item {{ padding: 12px 18px; margin: 2px 8px; border-radius: 8px; }}
QListWidget#sidebar::item:selected {{ background: {"#2e3b5e"}; color: white; }}
QListWidget#sidebar::item:hover:!selected {{ background: #2e3b5e; }}
QFrame#card {{ background: {CARD}; border: 1px solid #dde3ec; border-radius: 10px; }}
QLabel#title {{ font-size: 18pt; font-weight: 600; color: #1f2a44; }}
QLabel#cardValue {{ font-size: 24pt; font-weight: 700; }}
QLabel#cardCaption {{ color: {GRAY}; }}
QLabel#banner {{ padding: 8px 12px; border-radius: 6px; background: #fff3e0; color: #8a4b00; }}
QLabel#bannerError {{ padding: 8px 12px; border-radius: 6px; background: #fdecea; color: #8c1d18; }}
QLabel#bannerOk {{ padding: 8px 12px; border-radius: 6px; background: #e8f5e9; color: #1b5e20; }}
QPushButton {{ padding: 6px 14px; border-radius: 6px; border: 1px solid #c5cddb; background: white; }}
QPushButton:hover {{ background: #eef2f8; }}
QPushButton:disabled {{ color: #aaa; }}
QPushButton#primary {{ background: {BLUE}; color: white; border: none; }}
QPushButton#primary:hover {{ background: #1565c0; }}
QPushButton#primary:disabled {{ background: #9bbbe0; color: white; }}
QTableWidget {{ background: white; gridline-color: #e3e8f0; border: 1px solid #dde3ec; border-radius: 6px; }}
QHeaderView::section {{ background: #eaeef5; padding: 6px; border: none; font-weight: 600; }}
QProgressBar {{ border: 1px solid #c5cddb; border-radius: 4px; text-align: center; height: 16px; background: #f0f2f6; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 3px; }}
"""


EVENT_COLORS = {
    "ev": "#A6C9EC",
    "assignment": "#729CC2",
    "exam": "#35638E",
    "mochenet": "#bbabe3",
    "bagrut": "#7E57C2",
    "submitted": GREEN,
    "overdue": "#8e0000",
}
EVENT_NAMES = {
    "ev": "אירוע",
    "assignment": "משימה",
    "exam": "מבחן",
    "mochenet": "מתכונת",
    "bagrut": "בגרות",
    "submitted": "הוגש",
    "overdue": "התראה",
}

def deadline_color(days_left, submitted: bool) -> str:
    """Red = overdue/urgent, orange = upcoming, blue = active, green = submitted."""
    if submitted:
        return GREEN
    if days_left is None:
        return GRAY
    if days_left < 0 or days_left <= 1:
        return RED
    if days_left <= 7:
        return YELLOW
    return WHITE

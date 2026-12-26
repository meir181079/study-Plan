"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.gui import theme
from app.gui.app_context import AppContext
from app.gui.main_window import MainWindow
from app.utils.config_manager import ConfigManager, app_base_dir
from app.utils.logging_setup import setup_logging


def main() -> int:
    setup_logging(app_base_dir() / "logs")
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    theme.apply_light_palette(app)
    app.setStyleSheet(theme.STYLESHEET)
    ctx = AppContext(ConfigManager())
    window = MainWindow(ctx)
    window.show()
    if ctx.pending_startup_message:
        ctx.message.emit(*ctx.pending_startup_message)
    if not ctx.reload():
        window.prompt_for_workbook()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

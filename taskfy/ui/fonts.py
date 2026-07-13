from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QWidget


def app_font(point_size: int = 10) -> QFont:
    families = set(QFontDatabase.families())
    font = QFont("Segoe UI" if "Segoe UI" in families else QFont().defaultFamily())
    font.setPointSize(max(1, int(point_size)))
    return font


def safe_widget_font(widget: QWidget, point_size: int, *, bold: bool = False) -> QFont:
    font = QFont(widget.font())
    if font.pointSize() <= 0:
        font = app_font()
    font.setPointSize(max(1, int(point_size)))
    font.setBold(bold)
    return font

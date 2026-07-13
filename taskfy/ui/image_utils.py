from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap


def pixmap_from_file(path: str | Path | None) -> QPixmap:
    pixmap = QPixmap()
    if not path:
        return pixmap
    try:
        data = Path(path).read_bytes()
    except OSError:
        return pixmap
    pixmap.loadFromData(data)
    return pixmap


def circular_pixmap(path: str | Path | None, size: int) -> QPixmap:
    source = pixmap_from_file(path)
    if source.isNull():
        return QPixmap()

    side = max(1, int(size))
    scaled = source.scaled(
        side,
        side,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - side) // 2)
    y = max(0, (scaled.height() - side) // 2)
    cropped = scaled.copy(x, y, side, side)

    result = QPixmap(side, side)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path_clip = QPainterPath()
    path_clip.addEllipse(0, 0, side, side)
    painter.setClipPath(path_clip)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return result

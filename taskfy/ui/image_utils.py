from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter, QPainterPath, QPixmap

from taskfy.core.file_validation import is_far
from taskfy.core.services.gym_service import MAX_PHOTO

MOST_POINTS = 80_000_000
MOST_BYTES = 200 * 1024 * 1024
SMALL = 720  # Enough to recognize a machine, and small enough to go to the phone.


def image_format(data: bytes) -> str:
    """By the content. An SVG can point to files and to other computers, so it is not among them."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return "bmp" if data.startswith(b"BM") else ""


def read_image(
    data: bytes,
    formats: tuple[str, ...] = ("jpeg", "png", "gif", "webp", "bmp"),
    fit: Callable[[QSize], QSize] | None = None,
) -> QImage:
    """An image from outside, or an empty one. Of an animation, the first picture. `fit` chooses a smaller size."""
    kind = image_format(data)
    if kind not in formats:
        return QImage()
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    reader = QImageReader(buffer, kind.encode())
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if size.isValid() and size.width() * size.height() > MOST_POINTS:
        return QImage()
    reader.setAutoTransform(True)
    if fit and size.isValid():
        reader.setScaledSize(fit(size))
    return reader.read()


def read_picture(path: str | Path, fit: Callable[[QSize], QSize] | None = None) -> QImage:
    if is_far(path):
        return QImage()
    try:
        with Path(path).open("rb") as file:
            data = file.read(MOST_BYTES + 1)
    except (OSError, ValueError):
        return QImage()
    return QImage() if len(data) > MOST_BYTES else read_image(data, fit=fit)


def pixmap_from_file(path: str | Path | None) -> QPixmap:
    return QPixmap.fromImage(read_picture(path)) if path else QPixmap()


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


def small_jpeg(image: QImage) -> bytes | None:
    if image.isNull():
        return None
    if max(image.width(), image.height()) > SMALL:
        image = image.scaled(SMALL, SMALL, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.fill(Qt.GlobalColor.white)  # Where the picture was transparent.
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    for quality in (80, 60, 40):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if flat.save(buffer, "JPEG", quality) and buffer.size() <= MAX_PHOTO:
            return bytes(buffer.data())
    return None

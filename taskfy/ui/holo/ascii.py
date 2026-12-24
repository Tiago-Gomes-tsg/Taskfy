"""Turns a grid of lights into a picture made of characters.

The characters are drawn once for each size. After that a frame is only a copy of numbers, about ten times
cheaper than writing the same text with QPainter, and each character can have its own light and colour.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QImage, QPainter

RAMP = " .:-=+*oO#%@"  # From dark to bright.
SIGNS = "/\\_|()<>[]01'`"  # For lines that follow a shape and for data.
_ALL = RAMP + SIGNS
STEPS = len(RAMP)


def sign(character: str) -> int:
    return _ALL.index(character)


@lru_cache(maxsize=12)
def cell_of(height: int) -> tuple[int, int]:
    """Width and height, in pixels, of a character that is about `height` tall."""
    return max(3, round(height * 0.55)), max(5, height)


@lru_cache(maxsize=12)
def _glyphs(width: int, height: int) -> np.ndarray:
    """The coverage of each character: (character, line, column), from 0 to 1."""
    font = QFont("Consolas")
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(max(5, round(height * 0.98)))
    font.setBold(height < 14)  # Thin strokes vanish when they are this small.
    advance = QFontMetricsF(font).horizontalAdvance("M")
    sheet = QImage(width * len(_ALL), height, QImage.Format.Format_Alpha8)
    sheet.fill(0)
    painter = QPainter(sheet)
    painter.setFont(font)
    painter.setPen(QColor("#FFFFFF"))
    for index, character in enumerate(_ALL):
        painter.save()
        painter.setClipRect(index * width, 0, width, height)
        painter.translate(index * width + width / 2, 0)
        painter.scale(min(1.0, width / advance), 1)
        painter.drawText(QRectF(-width, -height * 0.25, width * 2, height * 1.5), Qt.AlignmentFlag.AlignCenter, character)
        painter.restore()
    painter.end()
    rows = np.frombuffer(sheet.constBits(), np.uint8).reshape(height, sheet.bytesPerLine())
    return (
        rows[:, : width * len(_ALL)].reshape(height, len(_ALL), width).transpose(1, 0, 2).astype(np.float32) / 255
    )


def ramp_sheet(cell: tuple[int, int]) -> QImage:
    """The characters from dark to bright, side by side, for the graphics chip."""
    numbers = np.concatenate(list(_glyphs(*cell)[:STEPS]), axis=1)
    width, height = cell[0] * STEPS, cell[1]
    pixels = np.repeat((numbers * 255).astype(np.uint8)[:, :, None], 4, axis=2)
    return QImage(pixels.tobytes(), width, height, width * 4, QImage.Format.Format_RGBA8888).copy()


def rgb(color: str | QColor) -> np.ndarray:
    value = QColor(color)
    return np.array([value.red(), value.green(), value.blue()], np.float32)


def compose(
    light: np.ndarray, ink: np.ndarray, cell: tuple[int, int], signs: np.ndarray | None = None, *, haze: float = 0.10
) -> QImage:
    """Draw a grid of lights, from 0 to 1. `ink` is one colour, or one for each character.

    `signs` picks a character by hand where it is not negative. `haze` is the glow behind the characters.
    """
    rows, columns = light.shape
    light = np.clip(light, 0, 1)
    chosen = np.minimum((light * STEPS).astype(np.intp), STEPS - 1)
    if signs is not None:
        chosen = np.where(signs >= 0, signs, chosen)
    width, height = cell
    strength = np.where(light > 0.02, 0.30 + 0.70 * light, 0).astype(np.float32)
    ink_gain = 1.7 if height < 8 else 1.0  # The strokes of tiny characters are only half a pixel.
    marks = _glyphs(width, height)[chosen] * ink_gain * strength[:, :, None, None] + (light * haze).astype(np.float32)[:, :, None, None]
    alpha = np.minimum(marks.transpose(0, 2, 1, 3).reshape(rows * height, columns * width), 1)
    pixels = np.empty((rows * height, columns * width, 4), np.uint8)
    if ink.ndim == 1:
        for channel in range(3):
            pixels[:, :, channel] = alpha * ink[channel]
    else:
        for channel in range(3):
            pixels[:, :, channel] = alpha * ink[:, :, channel].repeat(height, 0).repeat(width, 1)
    pixels[:, :, 3] = alpha * 255
    size = (columns * width, rows * height)
    return QImage(pixels.data, *size, size[0] * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()


def trace(icon: QIcon, columns: int, rows: int, cell: tuple[int, int]) -> np.ndarray:
    """The lights of an icon, to draw it with characters."""
    detail = 4
    side = min(columns * cell[0], rows * cell[1])
    picture = QImage(columns * detail, rows * detail, QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(0)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    wide, tall = side / cell[0] * detail, side / cell[1] * detail
    place = QRectF((picture.width() - wide) / 2, (picture.height() - tall) / 2, wide, tall)
    source = icon.pixmap(192, 192)
    painter.drawPixmap(place, source, QRectF(source.rect()))
    painter.end()
    numbers = np.frombuffer(picture.constBits(), np.uint8).reshape(rows * detail, columns * detail, 4)
    covered = numbers[:, :, 3].astype(np.float32) / 255
    return covered.reshape(rows, detail, columns, detail).mean((1, 3))


def glow(light: np.ndarray, ink: np.ndarray) -> QImage:
    """One pixel for each character. Painted over the whole picture, smoothed, it becomes the light in the air."""
    rows, columns = light.shape
    # Half of what the neighbours have, so that the light spreads.
    wide = np.pad(np.clip(light, 0, 1), 1)
    soft = (wide[1:-1, 1:-1] * 2 + wide[:-2, 1:-1] + wide[2:, 1:-1] + wide[1:-1, :-2] + wide[1:-1, 2:]) / 6
    pixels = np.empty((rows, columns, 4), np.uint8)
    pixels[:, :, :3] = soft[:, :, None] * ink
    pixels[:, :, 3] = soft * 255
    return QImage(pixels.data, columns, rows, columns * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()

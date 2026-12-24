"""Drawn landscapes to put behind the person."""

from __future__ import annotations

from collections.abc import Callable
from random import Random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)


def _sky(p: QPainter, w: float, h: float, *colors: str) -> None:
    gradient = QLinearGradient(0, 0, 0, h)
    for index, color in enumerate(colors):
        gradient.setColorAt(index / (len(colors) - 1), QColor(color))
    p.fillRect(QRectF(0, 0, w, h), gradient)


def _dot(p: QPainter, x: float, y: float, radius: float, color: str | QColor) -> None:
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x, y), radius, radius)


def _glow(p: QPainter, x: float, y: float, radius: float, color: str) -> None:
    gradient = QRadialGradient(x, y, radius)
    gradient.setColorAt(0, QColor(color))
    clear = QColor(color)
    clear.setAlpha(0)
    gradient.setColorAt(1, clear)
    p.setBrush(gradient)
    p.drawEllipse(QPointF(x, y), radius, radius)


def _hills(p: QPainter, w: float, h: float, base: float, height: float, color: str, dice: Random) -> None:
    path = QPainterPath(QPointF(0, h))
    path.lineTo(0, h * base)
    steps = 5
    for index in range(steps):
        middle = (index + 0.5) * w / steps
        path.quadTo(middle, h * (base - height * dice.uniform(0.4, 1.4)), (index + 1) * w / steps, h * base)
    path.lineTo(w, h)
    p.setBrush(QColor(color))
    p.drawPath(path)


def _stars(p: QPainter, w: float, h: float, count: int, dice: Random) -> None:
    for _ in range(count):
        shine = QColor(255, 255, 255, dice.randint(90, 255))
        _dot(p, dice.random() * w, dice.random() * h, h * dice.uniform(0.0012, 0.0038), shine)


def _space(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#0B0724", "#24104A", "#120A30")
    _glow(p, w * 0.25, h * 0.35, h * 0.6, "#66C245C9")
    _glow(p, w * 0.75, h * 0.7, h * 0.6, "#553A6BFF")
    _stars(p, w, h, 220, dice)
    x, y, radius = w * 0.83, h * 0.26, h * 0.13
    _dot(p, x, y, radius, "#F2A65A")
    _dot(p, x - radius * 0.25, y - radius * 0.25, radius * 0.66, "#F7BE7F")
    p.setPen(QPen(QColor("#FFE3B8"), h * 0.012))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.save()
    p.translate(x, y)
    p.rotate(-20)
    p.drawArc(QRectF(-radius * 1.8, -radius * 0.45, radius * 3.6, radius * 0.9), 150 * 16, 240 * 16)
    p.restore()
    p.setPen(Qt.PenStyle.NoPen)
    _dot(p, w * 0.13, h * 0.74, h * 0.07, "#6FD6D0")


def _beach(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#FF7E6B", "#FFB067", "#FFE29A")
    _glow(p, w * 0.72, h * 0.46, h * 0.42, "#CCFFF3C4")
    _dot(p, w * 0.72, h * 0.48, h * 0.11, "#FFF6D6")
    p.fillRect(QRectF(0, h * 0.56, w, h * 0.24), QColor("#2F8FA8"))
    for _ in range(40):
        y = h * dice.uniform(0.575, 0.78)
        p.setBrush(QColor(255, 236, 190, 120))
        p.drawRoundedRect(QRectF(w * dice.uniform(0.0, 0.96), y, w * dice.uniform(0.02, 0.09), h * 0.005), 2, 2)
    _hills(p, w, h, 0.8, 0.04, "#F2D29B", dice)
    trunk = QPainterPath(QPointF(w * 0.08, h))
    trunk.quadTo(w * 0.09, h * 0.6, w * 0.17, h * 0.3)
    p.strokePath(trunk, QPen(QColor("#5A3A32"), h * 0.03, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for dx, dy in ((-0.13, 0.05), (-0.1, -0.09), (0.02, -0.14), (0.13, -0.06), (0.14, 0.09)):
        leaf = QPainterPath(QPointF(w * 0.17, h * 0.3))
        leaf.quadTo(w * (0.17 + dx * 0.6), h * (0.3 + dy - 0.12), w * (0.17 + dx), h * (0.3 + dy + 0.06))
        leaf.quadTo(w * (0.17 + dx * 0.5), h * (0.3 + dy * 0.6), w * 0.17, h * 0.3)
        p.fillPath(leaf, QColor("#2E6B4F"))


def _forest(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#BFE6E8", "#E8F5D8", "#CBE6A8")
    _glow(p, w * 0.3, h * 0.2, h * 0.5, "#AAFFFBD6")
    _hills(p, w, h, 0.62, 0.16, "#8CC19A", dice)
    for base, size, color in ((0.74, 0.3, "#5E9E74"), (0.92, 0.46, "#3B7A57")):
        for index in range(9):
            x = w * (index + dice.uniform(0.1, 0.9)) / 9
            tall = h * size * dice.uniform(0.75, 1.15)
            p.setBrush(QColor("#5A4034"))
            p.drawRect(QRectF(x - tall * 0.035, h * base - tall * 0.12, tall * 0.07, tall * 0.2))
            p.setBrush(QColor(color))
            for level in range(3):
                bottom = h * base - tall * (0.1 + level * 0.25)
                half = tall * (0.28 - level * 0.065)
                tree = QPainterPath(QPointF(x - half, bottom))
                tree.lineTo(x + half, bottom)
                tree.lineTo(x, bottom - tall * 0.42)
                p.drawPath(tree)
        _hills(p, w, h, base + 0.02, 0.05, color, dice)


def _city(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#140B33", "#4A1E68", "#D14D86")
    _stars(p, w, h * 0.4, 60, dice)
    _dot(p, w * 0.78, h * 0.22, h * 0.09, "#FFE9C9")
    lights = ("#FFD166", "#6CE5E8", "#FF7AB6")
    for base, color, low, high in ((0.0, "#3A1C5C", 0.4, 0.62), (0.0, "#1D1038", 0.2, 0.46)):
        x = -w * 0.02
        while x < w:
            wide, tall = w * dice.uniform(0.06, 0.12), h * dice.uniform(low, high)
            p.setBrush(QColor(color))
            p.drawRect(QRectF(x, h * (1 - base) - tall, wide, tall))
            cell = h * 0.032
            for column in range(1, int(wide / cell) - 1):
                for line in range(1, int(tall / cell)):
                    if dice.random() < 0.38:
                        light = QColor(dice.choice(lights))
                        light.setAlpha(dice.randint(110, 235))
                        p.setBrush(light)
                        p.drawRect(QRectF(x + column * cell, h - tall + line * cell, cell * 0.45, cell * 0.55))
            x += wide + w * 0.004


def _aurora(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#06122B", "#0E2F4F", "#1C5566")
    _stars(p, w, h * 0.7, 140, dice)
    for color, base in (("#5CF2B2", 0.42), ("#58C9F5", 0.34), ("#B07CF7", 0.26)):
        for index in range(70):
            x = w * index / 70
            wave = 0.06 * dice.uniform(0.8, 1.2) * (1 + ((index % 23) - 11) / 14)
            tall = h * dice.uniform(0.18, 0.3)
            gradient = QLinearGradient(0, h * (base + wave) - tall, 0, h * (base + wave) + h * 0.05)
            clear, bright = QColor(color), QColor(color)
            clear.setAlpha(0)
            bright.setAlpha(70)
            gradient.setColorAt(0, clear)
            gradient.setColorAt(0.75, bright)
            gradient.setColorAt(1, clear)
            p.fillRect(QRectF(x, h * (base + wave) - tall, w / 42, tall + h * 0.05), gradient)
    _hills(p, w, h, 0.82, 0.22, "#16344A", dice)
    _hills(p, w, h, 0.92, 0.1, "#E3F1F6", dice)


def _stage(p: QPainter, w: float, h: float, dice: Random) -> None:
    _sky(p, w, h, "#5B2A86", "#A23B8F", "#F0708A")
    for _ in range(46):
        color = QColor(dice.choice(("#FFD166", "#FFFFFF", "#6CE5E8", "#FF9BC2")))
        color.setAlpha(dice.randint(60, 170))
        _dot(p, dice.random() * w, dice.random() * h, h * dice.uniform(0.008, 0.045), color)


SCENES: dict[str, tuple[str, Callable[[QPainter, float, float, Random], None]]] = {
    "space": ("Espaço", _space),
    "beach": ("Praia", _beach),
    "forest": ("Floresta", _forest),
    "city": ("Cidade", _city),
    "aurora": ("Aurora", _aurora),
    "stage": ("Festa", _stage),
}


def scene(name: str, width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    SCENES[name][1](painter, width, height, Random(7))
    painter.end()
    return image


def cover(source: QImage, width: int, height: int) -> QImage:
    """The picture cut to fill the whole size."""
    scaled = source.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    left, top = (scaled.width() - width) // 2, (scaled.height() - height) // 2
    return scaled.copy(left, top, width, height).convertToFormat(QImage.Format.Format_RGB32)

"""Cartoon masks and avatars drawn over the face, all by code.

Everything is drawn with the face as a ruler (see `Pose`): 0,0 is between the eyes, 1 is the width of
the face, and y grows towards the chin.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from taskfy.ui.camera.vision import Pose

INK = "#2A1B2E"
LINE = 0.028


def draw(painter: QPainter, costume: str, pose: Pose) -> None:
    if costume not in COSTUMES:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(pose.x, pose.y)
    painter.rotate(pose.angle)
    painter.scale(pose.size, pose.size)
    COSTUMES[costume][1](painter, pose)
    painter.restore()


# Building blocks


def _style(p: QPainter, fill: str | QBrush | None, line: str | None = INK, width: float = LINE) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush if fill is None else fill if isinstance(fill, QBrush) else QColor(fill))
    pen = QPen(QColor(line), width) if line else QPen(Qt.PenStyle.NoPen)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)


def _oval(p: QPainter, x: float, y: float, rx: float, ry: float) -> None:
    p.drawEllipse(QPointF(x, y), rx, ry)


def _path(*steps: tuple) -> QPainterPath:
    """Path from tuples: 2 numbers move or draw a line, 4 draw a curve with one control point, 6 with two."""
    path = QPainterPath(QPointF(*steps[0]))
    for step in steps[1:]:
        points = [QPointF(step[i], step[i + 1]) for i in range(0, len(step), 2)]
        (path.lineTo, path.quadTo, path.cubicTo)[len(points) - 1](*points)
    return path


def _closed(*steps: tuple) -> QPainterPath:
    path = _path(*steps)
    path.closeSubpath()
    return path


def _sides(p: QPainter, paint: Callable[[], None]) -> None:
    """Paint the same thing on both sides of the face."""
    for direction in (1, -1):
        p.save()
        p.scale(direction, 1)
        paint()
        p.restore()


def _shade(top: str, bottom: str, start: float = -0.8, end: float = 1.0) -> QBrush:
    gradient = QLinearGradient(0, start, 0, end)
    gradient.setColorAt(0, QColor(top))
    gradient.setColorAt(1, QColor(bottom))
    return QBrush(gradient)


def _features(p: QPainter, pose: Pose) -> None:
    """The features of an avatar slide to the side when the head turns."""
    p.translate(pose.turn * 0.2, 0)


def _eye(p: QPainter, x: float, y: float, radius: float, openness: float, turn: float, iris: str = INK) -> None:
    if openness < 0.25:
        _style(p, None, INK, 0.035)
        p.drawPath(_path((x - radius, y), (x, y + radius * 0.7, x + radius, y)))
        return
    height = radius * (0.45 + 0.55 * openness) * 1.15
    _style(p, "#FFFFFF")
    _oval(p, x, y, radius, height)
    look = x + turn * radius * 0.35
    _style(p, iris, None)
    _oval(p, look, y, radius * 0.6, min(radius * 0.68, height * 0.85))
    if iris != INK:
        _style(p, INK, None)
        _oval(p, look, y, radius * 0.32, min(radius * 0.38, height * 0.6))
    _style(p, "#FFFFFF", None)
    _oval(p, look + radius * 0.2, y - height * 0.32, radius * 0.17, radius * 0.17)


def _eyes(p: QPainter, pose: Pose, gap: float, y: float, radius: float, iris: str = INK) -> None:
    _eye(p, -gap, y, radius, pose.left_open, pose.turn, iris)
    _eye(p, gap, y, radius, pose.right_open, pose.turn, iris)


def _mouth(p: QPainter, pose: Pose, y: float, width: float, tongue: str = "#F2717F") -> None:
    """A mouth that opens and smiles with the person."""
    half = width * (0.8 + 0.35 * pose.smile)
    bend = 0.03 + 0.09 * pose.smile
    if pose.mouth_open < 0.08:
        _style(p, None, INK, 0.032)
        p.drawPath(_path((-half, y - bend * 0.4), (0, y + bend * 1.6, half, y - bend * 0.4)))
        return
    drop = 0.1 + 0.36 * pose.mouth_open
    shape = _closed((-half, y - bend * 0.4), (0, y + bend, half, y - bend * 0.4), (half * 0.9, y + drop * 1.25, -half * 0.9, y + drop * 1.25, -half, y - bend * 0.4))
    _style(p, "#6B1D35")
    p.drawPath(shape)
    p.save()
    p.setClipPath(shape)
    _style(p, tongue, None)
    _oval(p, 0, y + drop * 0.98, half * 0.62, drop * 0.38)
    p.restore()
    _style(p, None)
    p.drawPath(shape)


def _cheeks(p: QPainter, gap: float, y: float, color: str = "#66FF7A8A") -> None:
    _style(p, color, None)
    _sides(p, lambda: _oval(p, gap, y, 0.1, 0.065))


def _whiskers(p: QPainter, x: float, y: float, color: str = INK) -> None:
    _style(p, None, color, 0.016)
    for lift in (-0.07, 0, 0.07):
        p.drawPath(_path((x, y + lift * 0.5), (x + 0.16, y + lift - 0.02, x + 0.34, y + lift * 1.7)))


# Masks: the real face stays visible


def _ears_cat(p: QPainter, fill: str | QBrush, inside: str, top: float) -> None:
    def ear() -> None:
        _style(p, fill)
        p.drawPath(_closed((0.12, top + 0.02), (0.3, top - 0.26, 0.43, top - 0.42), (0.56, top - 0.14, 0.52, top + 0.2), (0.32, top + 0.02, 0.12, top + 0.02)))
        _style(p, inside, None)
        p.drawPath(_closed((0.24, top - 0.03), (0.34, top - 0.2, 0.41, top - 0.29), (0.48, top - 0.1, 0.46, top + 0.08), (0.34, top - 0.02, 0.24, top - 0.03)))

    _sides(p, ear)


def _cat(p: QPainter, pose: Pose) -> None:
    _ears_cat(p, "#3B3142", "#F49AB0", pose.forehead - 0.12)
    x, y = pose.nose
    p.translate(x, y)
    _sides(p, lambda: _whiskers(p, 0.17, 0.05, "#FFFFFF"))
    _sides(p, lambda: _whiskers(p, 0.17, 0.056))
    _style(p, "#F2788F")
    p.drawPath(_closed((-0.09, -0.04), (0, -0.075, 0.09, -0.04), (0.07, 0.05, 0, 0.065), (-0.07, 0.05, -0.09, -0.04)))


def _dog(p: QPainter, pose: Pose) -> None:
    top = pose.forehead

    def ear() -> None:
        _style(p, _shade("#A86B3C", "#7B4A27", top - 0.2, 0.5))
        p.drawPath(_closed((0.2, top - 0.1), (0.5, top - 0.32, 0.72, top + 0.02), (0.86, top + 0.42, 0.7, top + 0.66), (0.54, top + 0.62, 0.53, top + 0.26), (0.42, top + 0.02, 0.2, top - 0.1)))

    _sides(p, ear)
    if pose.mouth_open > 0.18:
        x, y = pose.mouth
        length = 0.14 + 0.3 * pose.mouth_open
        _style(p, "#F2717F")
        p.drawPath(_closed((x - 0.1, y + 0.03), (x + 0.1, y + 0.03), (x + 0.14, y + length * 1.3, x - 0.14, y + length * 1.3, x - 0.1, y + 0.03)))
        _style(p, None, "#B8405A", 0.016)
        p.drawPath(_path((x, y + 0.05), (x, y + length * 0.75)))
    x, y = pose.nose
    _style(p, "#2F2530")
    p.drawPath(_closed((x - 0.13, y - 0.05), (x, y - 0.12, x + 0.13, y - 0.05), (x + 0.13, y + 0.08, x, y + 0.09), (x - 0.13, y + 0.08, x - 0.13, y - 0.05)))
    _style(p, "#99FFFFFF", None)
    _oval(p, x - 0.04, y - 0.05, 0.035, 0.018)


def _bunny(p: QPainter, pose: Pose) -> None:
    top = pose.forehead

    def ear() -> None:
        _style(p, "#FFF6F2")
        p.drawPath(_closed((0.08, top - 0.02), (0.02, top - 0.6, 0.26, top - 0.88), (0.46, top - 0.6, 0.36, top + 0.02), (0.22, top - 0.06, 0.08, top - 0.02)))
        _style(p, "#F9B3C2", None)
        p.drawPath(_closed((0.15, top - 0.12), (0.12, top - 0.55, 0.25, top - 0.74), (0.37, top - 0.52, 0.3, top - 0.1), (0.22, top - 0.14, 0.15, top - 0.12)))

    _sides(p, ear)
    x, y = pose.nose
    _style(p, "#F2788F")
    _oval(p, x, y, 0.075, 0.055)
    x, y = pose.mouth
    y += 0.01 + 0.02 * pose.mouth_open
    _style(p, "#FFFFFF")
    for side in (-0.075, 0.005):
        p.drawRoundedRect(QRectF(x + side, y, 0.07, 0.13), 0.02, 0.02)


def _lens(x: float) -> QPainterPath:
    return _closed((x - 0.19, -0.1), (x + 0.19, -0.1), (x + 0.2, 0.17, x, 0.18), (x - 0.2, 0.17, x - 0.19, -0.1))


def _shades(p: QPainter, pose: Pose) -> None:
    left, right = pose.left_eye[0], pose.right_eye[0]
    _style(p, None, "#15101A", 0.05)
    p.drawLine(QPointF(left - 0.17, -0.08), QPointF(-0.53, -0.1))
    p.drawLine(QPointF(right + 0.17, -0.08), QPointF(0.53, -0.1))
    p.drawLine(QPointF(left, -0.08), QPointF(right, -0.08))
    for x in (left, right):
        _style(p, _shade("#15101A", "#4B3A63", -0.1, 0.2), "#15101A", 0.03)
        p.drawPath(_lens(x))
        p.save()
        p.setClipPath(_lens(x))
        _style(p, "#55FFFFFF", None)
        p.drawPath(_closed((x - 0.12, 0.2), (x + 0.02, -0.12), (x + 0.09, -0.12), (x - 0.05, 0.2)))
        p.restore()


def _gentleman(p: QPainter, pose: Pose) -> None:
    top = pose.forehead + 0.02
    _style(p, _shade("#453A52", "#241C2B", top - 0.8, top))
    p.drawPath(_closed((-0.4, top - 0.06), (-0.44, top - 0.76), (0, top - 0.84, 0.44, top - 0.76), (0.4, top - 0.06)))
    _style(p, "#C8324A")
    p.drawPath(_closed((-0.4, top - 0.08), (-0.41, top - 0.24), (0, top - 0.2, 0.41, top - 0.24), (0.4, top - 0.08), (0, top - 0.02, -0.4, top - 0.08)))
    _style(p, "#2E2438")
    p.drawPath(_closed((-0.72, top - 0.12), (0, top + 0.02, 0.72, top - 0.12), (0.66, top + 0.06, 0, top + 0.08), (-0.66, top + 0.06, -0.72, top - 0.12)))
    p.translate(pose.mouth[0], (pose.nose[1] + pose.mouth[1]) / 2 + 0.03)
    _style(p, "#3A2418")

    def half() -> None:
        p.drawPath(_closed((0, -0.05), (0.12, -0.1, 0.24, 0.0), (0.32, 0.05, 0.4, -0.08), (0.42, 0.1, 0.24, 0.11), (0.1, 0.11, 0, 0.03)))

    _sides(p, half)


def _crown(p: QPainter, pose: Pose) -> None:
    base = pose.forehead + 0.0
    _style(p, _shade("#FFE27A", "#F0A92E", base - 0.6, base))
    p.drawPath(_closed((-0.46, base), (-0.55, base - 0.46), (-0.28, base - 0.2), (0, base - 0.6), (0.28, base - 0.2), (0.55, base - 0.46), (0.46, base), (0, base + 0.08, -0.46, base)))
    for x, y in ((-0.55, -0.48), (0, -0.62), (0.55, -0.48)):
        _style(p, "#FFF3C2")
        _oval(p, x, base + y, 0.05, 0.05)
    for x, color in ((-0.27, "#45B6E8"), (0, "#E8486A"), (0.27, "#45B6E8")):
        _style(p, color)
        _oval(p, x, base - 0.075, 0.055, 0.055)


def _pirate(p: QPainter, pose: Pose) -> None:
    top = pose.forehead
    _style(p, None, "#1D1522", 0.035)
    x, y = pose.left_eye
    p.drawLine(QPointF(x + 0.1, y - 0.1), QPointF(0.5, top + 0.12))
    p.drawLine(QPointF(x - 0.12, y - 0.04), QPointF(-0.54, -0.1))
    _style(p, "#1D1522")
    p.drawPath(_closed((x - 0.17, y - 0.12), (x, y - 0.18, x + 0.17, y - 0.12), (x + 0.17, y + 0.16, x, y + 0.17), (x - 0.17, y + 0.16, x - 0.17, y - 0.12)))
    _style(p, _shade("#3A2F45", "#1D1522", top - 0.6, top))
    p.drawPath(_closed((-0.78, top + 0.06), (-0.6, top - 0.36, -0.26, top - 0.44), (0, top - 0.72, 0.26, top - 0.44), (0.6, top - 0.36, 0.78, top + 0.06), (0, top - 0.16, -0.78, top + 0.06)))
    _style(p, None, "#F2C14E", 0.03)
    p.drawPath(_path((-0.68, top - 0.02), (0, top - 0.24, 0.68, top - 0.02)))
    # Skull and bones.
    _style(p, None, "#FFFFFF", 0.045)
    p.drawLine(QPointF(-0.15, top - 0.4), QPointF(0.15, top - 0.24))
    p.drawLine(QPointF(0.15, top - 0.4), QPointF(-0.15, top - 0.24))
    _style(p, "#FFFFFF", None)
    _oval(p, 0, top - 0.37, 0.095, 0.085)
    p.drawRoundedRect(QRectF(-0.05, top - 0.32, 0.1, 0.09), 0.02, 0.02)
    _style(p, "#1D1522", None)
    _oval(p, -0.037, top - 0.36, 0.024, 0.026)
    _oval(p, 0.037, top - 0.36, 0.024, 0.026)


def _hero(p: QPainter, pose: Pose) -> None:
    shape = _closed((0, -0.1), (0.2, -0.24, 0.58, -0.24), (0.56, 0.08, 0.36, 0.17), (0.16, 0.2, 0.06, 0.1), (0, 0.06, -0.06, 0.1), (-0.16, 0.2, -0.36, 0.17), (-0.56, 0.08, -0.58, -0.24), (-0.2, -0.24, 0, -0.1))
    holes = QPainterPath()
    for x, y in (pose.left_eye, pose.right_eye):
        holes.addEllipse(QPointF(x, y), 0.13, 0.075)
    _style(p, _shade("#F0506E", "#B4233F", -0.25, 0.2))
    p.drawPath(shape.subtracted(holes))
    _style(p, "#FFD95A")
    star = QPainterPath()
    for index in range(10):
        radius = 0.075 if index % 2 == 0 else 0.032
        point = QPointF(0, -0.2) + _around(index * 36 - 90, radius)
        star.moveTo(point) if index == 0 else star.lineTo(point)
    star.closeSubpath()
    p.drawPath(star)


def _around(degrees: float, radius: float) -> QPointF:
    path = QPainterPath()
    path.arcMoveTo(QRectF(-radius, -radius, radius * 2, radius * 2), -degrees)
    return path.currentPosition()


def _santa(p: QPainter, pose: Pose) -> None:
    top = pose.forehead + 0.02
    _style(p, _shade("#EE4B5E", "#B81F38", top - 0.8, top))
    p.drawPath(_closed((-0.5, top), (-0.42, top - 0.72, 0.1, top - 0.8), (0.6, top - 0.78, 0.8, top - 0.2), (0.6, top - 0.34, 0.44, top - 0.36), (0.52, top - 0.2, 0.5, top)))
    _style(p, "#FFFFFF")
    _oval(p, 0.8, top - 0.16, 0.12, 0.12)
    p.drawRoundedRect(QRectF(-0.62, top - 0.12, 1.24, 0.22), 0.11, 0.11)
    # Beard, with room for the mouth.
    x, y = pose.mouth
    beard = _closed((-0.52, 0.22), (-0.3, 0.4, x - 0.1, y - 0.13), (x, y - 0.17, x + 0.1, y - 0.13), (0.3, 0.4, 0.52, 0.22), (0.6, 0.8, 0.34, 1.1), (0.18, 1.12, 0, 1.36), (-0.18, 1.12, -0.34, 1.1), (-0.6, 0.8, -0.52, 0.22))
    hole = QPainterPath()
    hole.addEllipse(QPointF(x, y + 0.02 + pose.mouth_open * 0.03), pose.mouth_width / 2 + 0.02, 0.07 + pose.mouth_open * 0.17)
    _style(p, _shade("#FFFFFF", "#DDE3EE", 0.2, 1.3))
    p.drawPath(beard.subtracted(hole))


# Avatars: they cover the whole head


def _head(p: QPainter, fill: QBrush, width: float = 0.78, top: float = -0.78, bottom: float = 1.1) -> QPainterPath:
    middle = (top + bottom) / 2 + 0.1
    path = _closed((0, top), (width * 0.75, top, width, middle - 0.5, width, middle), (width, bottom - 0.12, width * 0.5, bottom, 0, bottom), (-width * 0.5, bottom, -width, bottom - 0.12, -width, middle), (-width, middle - 0.5, -width * 0.75, top, 0, top))
    _style(p, fill)
    p.drawPath(path)
    return path


def _fox(p: QPainter, pose: Pose) -> None:
    def ear() -> None:
        _style(p, "#E8722C")
        p.drawPath(_closed((0.12, -0.66), (0.36, -1.22, 0.62, -1.3), (0.84, -0.9, 0.74, -0.24)))
        _style(p, "#4A2B33", None)
        p.drawPath(_closed((0.36, -0.72), (0.48, -1.0, 0.6, -1.1), (0.7, -0.84, 0.66, -0.5)))

    _sides(p, ear)
    shape = _closed((0, -0.8), (0.6, -0.8, 0.92, -0.3, 0.98, 0.3), (0.7, 0.8, 0.14, 1.12), (0, 1.18, -0.14, 1.12), (-0.7, 0.8, -0.98, 0.3), (-0.92, -0.3, -0.6, -0.8, 0, -0.8))
    _style(p, _shade("#FA9440", "#E8722C"))
    p.drawPath(shape)
    p.save()
    p.setClipPath(shape)
    _features(p, pose)
    _style(p, "#FFF4E6", None)
    _sides(p, lambda: p.drawPath(_closed((-0.02, 0.36), (0.3, 0.06, 1.3, 0.24), (1.0, 1.3), (-0.02, 1.3))))
    p.restore()
    _style(p, None)
    p.drawPath(shape)
    _features(p, pose)
    _cheeks(p, 0.56, 0.42)
    _eyes(p, pose, 0.34, 0.08, 0.16, "#7A4A1E")
    _mouth(p, pose, 0.72, 0.2)
    _style(p, INK)
    _oval(p, 0, 0.52, 0.11, 0.08)
    _style(p, "#AAFFFFFF", None)
    _oval(p, -0.03, 0.49, 0.03, 0.015)


def _panda(p: QPainter, pose: Pose) -> None:
    _style(p, "#2E2733")
    _sides(p, lambda: _oval(p, 0.66, -0.66, 0.26, 0.26))
    _head(p, _shade("#FFFFFF", "#E6E3EC"), 0.94, -0.84, 1.08)
    _features(p, pose)

    def patch() -> None:
        p.save()
        p.translate(0.36, 0.1)
        p.rotate(28)
        _style(p, "#2E2733", None)
        _oval(p, 0, 0, 0.22, 0.28)
        p.restore()

    _sides(p, patch)
    for x, openness in ((-0.34, pose.left_open), (0.34, pose.right_open)):
        if openness < 0.25:
            _style(p, None, "#FFFFFF", 0.035)
            p.drawPath(_path((x - 0.1, 0.08), (x, 0.16, x + 0.1, 0.08)))
        else:
            _eye(p, x, 0.08, 0.125, openness, pose.turn)
    _cheeks(p, 0.58, 0.46)
    _mouth(p, pose, 0.62, 0.17)
    _style(p, "#2E2733")
    _oval(p, 0, 0.44, 0.105, 0.07)


def _frog(p: QPainter, pose: Pose) -> None:
    _style(p, _shade("#8AD65A", "#5BAE3C"))
    _sides(p, lambda: _oval(p, 0.48, -0.62, 0.32, 0.32))
    _head(p, _shade("#8AD65A", "#5BAE3C"), 1.02, -0.6, 1.06)
    _style(p, "#8AD65A", None)
    _sides(p, lambda: _oval(p, 0.44, -0.5, 0.25, 0.22))
    _eye(p, -0.48 + pose.turn * 0.05, -0.62, 0.21, pose.left_open, pose.turn, "#F2B32B")
    _eye(p, 0.48 + pose.turn * 0.05, -0.62, 0.21, pose.right_open, pose.turn, "#F2B32B")
    _features(p, pose)
    _style(p, "#3E7F2A", None)
    _sides(p, lambda: _oval(p, 0.07, 0.14, 0.022, 0.03))
    _cheeks(p, 0.66, 0.36, "#88F78F6B")
    _mouth(p, pose, 0.42, 0.46)


def _robot(p: QPainter, pose: Pose) -> None:
    _style(p, None, INK, 0.05)
    p.drawLine(QPointF(0, -0.8), QPointF(0, -1.06))
    _style(p, "#FF6B6B" if pose.mouth_open < 0.15 else "#FFE066")
    _oval(p, 0, -1.12, 0.09, 0.09)
    _style(p, "#7C8AA5")
    _sides(p, lambda: p.drawRoundedRect(QRectF(0.8, -0.16, 0.18, 0.42), 0.06, 0.06))
    _style(p, _shade("#D9E2F2", "#9DACC7"))
    p.drawRoundedRect(QRectF(-0.84, -0.8, 1.68, 1.86), 0.26, 0.26)
    _style(p, "#1E2B45")
    p.drawRoundedRect(QRectF(-0.68, -0.4, 1.36, 0.74), 0.18, 0.18)
    _style(p, "#6E7D99", None)
    for x in (-0.7, 0.7):
        for y in (-0.62, 0.9):
            _oval(p, x, y, 0.035, 0.035)
    _features(p, pose)
    for x, openness in ((-0.32, pose.left_open), (0.32, pose.right_open)):
        height = 0.02 + 0.13 * openness
        _style(p, "#3349E8FF", None)
        p.drawRoundedRect(QRectF(x - 0.18, -0.03 - height - 0.04, 0.36, height * 2 + 0.08), 0.1, 0.1)
        _style(p, "#5CF0FF", None)
        p.drawRoundedRect(QRectF(x - 0.13, -0.03 - height, 0.26, height * 2), min(0.08, height), min(0.08, height))
    # The bars of the mouth rise with the voice.
    _style(p, "#1E2B45")
    p.drawRoundedRect(QRectF(-0.42, 0.5, 0.84, 0.36), 0.1, 0.1)
    _style(p, "#7CFFB2", None)
    for index, share in enumerate((0.5, 0.8, 1.0, 0.65, 1.0, 0.8, 0.5)):
        height = 0.02 + 0.11 * share * pose.mouth_open
        p.drawRoundedRect(QRectF(-0.33 + index * 0.1, 0.68 - height, 0.06, height * 2), 0.02, 0.02)


def _alien(p: QPainter, pose: Pose) -> None:
    _style(p, None, INK, 0.045)
    _sides(p, lambda: p.drawPath(_path((0.3, -0.86), (0.36, -1.12, 0.5, -1.2))))
    _style(p, "#C9F56B")
    _sides(p, lambda: _oval(p, 0.52, -1.22, 0.08, 0.08))
    shape = _closed((0, -1.0), (0.7, -1.0, 1.02, -0.6, 0.92, -0.08), (0.84, 0.5, 0.34, 1.12, 0, 1.12), (-0.34, 1.12, -0.84, 0.5, -0.92, -0.08), (-1.02, -0.6, -0.7, -1.0, 0, -1.0))
    _style(p, _shade("#B79CF5", "#7C5BD6"))
    p.drawPath(shape)
    _features(p, pose)
    for x, tilt, openness in ((-0.36, 24, pose.left_open), (0.36, -24, pose.right_open)):
        p.save()
        p.translate(x, 0.02)
        p.rotate(tilt)
        if openness < 0.25:
            _style(p, None, INK, 0.04)
            p.drawPath(_path((-0.22, 0), (0, 0.08, 0.22, 0)))
        else:
            _style(p, "#1B1230")
            _oval(p, 0, 0, 0.27, 0.09 + 0.1 * openness)
            _style(p, "#CCFFFFFF", None)
            _oval(p, 0.09, -0.06 * openness, 0.06, 0.035)
        p.restore()
    _style(p, "#4F3699", None)
    _sides(p, lambda: _oval(p, 0.045, 0.42, 0.018, 0.026))
    _mouth(p, pose, 0.66, 0.16, "#7BE08A")


def _pumpkin(p: QPainter, pose: Pose) -> None:
    _style(p, "#4E8A3A")
    p.drawPath(_closed((-0.1, -0.74), (-0.1, -1.0, -0.24, -1.12), (-0.04, -1.2, 0.02, -1.14), (0.12, -0.98, 0.12, -0.74)))
    _style(p, _shade("#FF9F3F", "#E0661B"))
    _sides(p, lambda: _oval(p, 0.56, 0.16, 0.5, 0.88))
    _sides(p, lambda: _oval(p, 0.3, 0.16, 0.48, 0.93))
    _oval(p, 0, 0.16, 0.34, 0.95)
    _features(p, pose)
    glow = QRadialGradient(0, 0.3, 0.9)
    glow.setColorAt(0, QColor("#FFF3A0"))
    glow.setColorAt(1, QColor("#FFB52E"))
    light = QBrush(glow)
    for x, inner, openness in ((-0.36, 1, pose.left_open), (0.36, -1, pose.right_open)):
        height = 0.04 + 0.26 * openness
        _style(p, light)
        p.drawPath(_closed((x - 0.19, 0.16), (x + 0.19, 0.16), (x + 0.08 * inner, 0.16 - height)))
    p.drawPath(_closed((-0.07, 0.36), (0.07, 0.36), (0, 0.25)))
    drop = 0.12 + 0.24 * pose.mouth_open
    y = 0.52
    p.drawPath(_closed((-0.52, y - 0.04), (-0.3, y + 0.07), (-0.24, y + 0.0 + drop * 0.55), (-0.13, y + 0.09), (0.13, y + 0.09), (0.24, y + drop * 0.55), (0.3, y + 0.07), (0.52, y - 0.04), (0.42, y + drop * 1.3, 0.12, y + drop * 1.45), (0.06, y + drop * 1.02), (-0.06, y + drop * 1.02), (-0.12, y + drop * 1.45), (-0.42, y + drop * 1.3, -0.52, y - 0.04)))


MASKS = {
    "cat": ("Gato", _cat),
    "dog": ("Cachorro", _dog),
    "bunny": ("Coelho", _bunny),
    "shades": ("Óculos escuros", _shades),
    "gentleman": ("Cartola", _gentleman),
    "crown": ("Coroa", _crown),
    "pirate": ("Pirata", _pirate),
    "hero": ("Super-herói", _hero),
    "santa": ("Papai Noel", _santa),
}
AVATARS = {
    "fox": ("Raposa", _fox),
    "panda": ("Panda", _panda),
    "frog": ("Sapo", _frog),
    "robot": ("Robô", _robot),
    "alien": ("Alienígena", _alien),
    "pumpkin": ("Abóbora", _pumpkin),
}
COSTUMES = MASKS | AVATARS


def plain_face(painter: QPainter, pose: Pose) -> None:
    """A simple person, used to show the masks and filters before the camera is on."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(pose.x, pose.y)
    painter.scale(pose.size, pose.size)
    _style(painter, "#5B7FD1")
    painter.drawPath(_closed((-0.95, 1.9), (-0.9, 1.22, -0.2, 1.12), (0.2, 1.12), (0.9, 1.22, 0.95, 1.9)))
    _style(painter, "#D79B73")
    painter.drawRoundedRect(QRectF(-0.17, 0.75, 0.34, 0.5), 0.1, 0.1)
    _style(painter, "#4A2F2A")
    _oval(painter, 0, -0.2, 0.62, 0.62)
    _head(painter, QBrush(QColor("#EDB88F")), 0.5, -0.45, 0.92)
    _style(painter, "#4A2F2A", None)
    painter.drawPath(_closed((-0.5, -0.12), (-0.44, -0.62, 0.1, -0.58), (0.52, -0.52, 0.5, -0.12), (0.4, -0.3, 0.12, -0.32), (-0.3, -0.3, -0.5, -0.12)))
    _eyes(painter, pose, 0.22, 0.02, 0.085)
    _style(painter, None, "#B97A54", 0.025)
    painter.drawPath(_path((-0.04, 0.32), (0, 0.37, 0.05, 0.32)))
    _mouth(painter, pose, 0.56, 0.16)
    painter.restore()

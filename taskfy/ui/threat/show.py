"""What the user sees in the threat mode: the eye takes the window, and the game happens on top of everything.

It only covers the window. The page below stays as it was, and Esc brings it back at once. Nothing blinks: the light
changes slowly, because quick flashes can hurt people.
"""

from __future__ import annotations

import math
import random
import time

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from taskfy.ui import motion
from taskfy.ui.holo import ascii, eye
from taskfy.ui.holo.shell import cave
from taskfy.ui.threat import game as rules
from taskfy.ui.threat.voice import Noise

OMEN = 5.4  # Seconds before the game starts.
BLOOD, FIRE, BONE, DARK, SHIP = "#FF2020", "#FF8A3C", "#FFE3D6", "#0A0003", "#7CF2FF"
FRAME_MS = 16
EYE_EVERY = 0.085  # The big eye is redrawn less often than the rest.
UNITS = 100  # The height of the game, in characters of the smallest size.
LINES = ((0.5, "Eu vejo tudo o que você faz."), (2.9, "Agora quem manda aqui sou eu."))
TAUNTS = ("Eu não pisco.", "Você não vai fechar esta janela.", "Olhe para mim.", "Mais perto.", "Eu sei onde você clica.")
STYLE = f"""
QPushButton {{ background: rgba(20, 0, 4, 200); color: {BONE}; border: 1px solid {BLOOD}; border-radius: 2px;
  padding: 7px 14px; font: 600 13px Consolas; }}
QPushButton:hover, QPushButton:focus {{ background: {BLOOD}; color: #1A0004; }}
"""


def mono(pixels: float, bold: bool = True) -> QFont:
    font = QFont("Consolas")
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(max(6, round(pixels)))
    font.setBold(bold)
    return font


def sprite(rows: tuple[str, ...], color: str, cell: float, ratio: float) -> QPixmap:
    """A drawing made of characters, with its own light around."""
    tall = cell * rules.TALL
    wide = len(rows[0]) * cell
    picture = QPixmap(math.ceil((wide + 2 * cell) * ratio), math.ceil((len(rows) * tall + 2 * cell) * ratio))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    font = mono(tall * 0.96)
    painter.setFont(font)
    squeeze = cell / QFontMetricsF(font).horizontalAdvance("M")
    for spread, strength in ((0.35, 0.16), (0.15, 0.25), (0.0, 1.0)):
        painter.setOpacity(strength)
        painter.setPen(QColor(color))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)) if spread else ((0, 0),):
            for number, text in enumerate(rows):
                for column, mark in enumerate(text):
                    if mark == " ":
                        continue
                    painter.save()
                    painter.translate((column + 1.5 + dx * spread) * cell, cell + (number + 0.5) * tall + dy * spread * cell)
                    painter.scale(squeeze, 1)
                    painter.drawText(QRectF(-tall, -tall, tall * 2, tall * 2), Qt.AlignmentFlag.AlignCenter, mark)
                    painter.restore()
    painter.end()
    return picture


class ThreatShow(QWidget):
    """Lives from the first sign until the user leaves. `closed` tells the points."""

    closed = Signal(int)
    VICTORY = "ELA FECHOU O OLHO"
    covers_programs = True  # A program of the Oficina steps aside while this is open.

    def __init__(self, shell: QWidget, name: str, noise: Noise, *, best: int = 0, start: QRect | None = None):
        below = shell.grab()  # What the user was seeing, to be torn.
        super().__init__(shell)
        self.name, self.noise, self.best = name, noise, best
        self.setObjectName("Threat")
        self.setAccessibleName("Modo ameaça, um jogo. Esc sai.")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setStyleSheet(STYLE)
        self._previous = shell.window().focusWidget()
        self._below = below
        self._start = QRectF(start or QRect(shell.width() - 150, shell.height() - 90, 132, 66))
        self.phase = "omen" if motion.on() else "play"
        self.paused = ""
        self.game: rules.Game | None = None
        self._keys: set[int] = set()
        self._mouse_goal: float | None = None
        self._fire = False
        self._clock = 0.0  # Seconds since the start, without the pauses.
        self._since = 0.0  # When this phase began.
        self._debt = 0.0
        self._before = time.perf_counter()
        self._shake = self._red = 0.0
        self._beat = False
        self._taunt = ("", 0.0)
        self._next_taunt = 9.0
        self._gaze = [0.0, 0.0]
        self._eye_picture: QImage | None = None
        self._eye_light: QImage | None = None
        self._eye_at = -1.0
        self._drawing = None
        self._sprites: dict[tuple, QPixmap] = {}
        self._scene: QPixmap | None = None
        self._said: set[str] = set()
        self._tear = random.Random(3)
        self._prepare()
        self._build()
        shell.installEventFilter(self)
        self.setGeometry(shell.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.noise.play("drone")
        if self.phase == "omen":
            self.noise.play("whisper")
        else:
            self._begin()

    def _prepare(self) -> None:
        """For the other games."""

    def _build(self) -> None:
        self.mute = QPushButton("Som: sim (M)")
        self.leave = QPushButton("Sair (Esc)")
        self.again = QPushButton("Jogar de novo")
        self.mute.clicked.connect(self._change_sound)
        self.leave.clicked.connect(self.finish)
        self.again.clicked.connect(self._begin)
        for item in (self.mute, self.leave, self.again):
            item.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.hide()
        self.mute.setVisible(self.noise.volume > 0)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.mute)
        top.addWidget(self.leave)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 0)
        layout.addLayout(top)
        layout.addStretch(7)
        layout.addWidget(self.again, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(2)
        self._show_sound()

    # The game

    def _begin(self) -> None:
        self.again.hide()
        self.phase, self._since = "play", self._clock
        self._start_game()
        self.noise.play("drone")
        self.setFocus()

    def _start_game(self) -> None:
        width = max(110.0, min(200.0, UNITS * self.width() / max(1, self.height())))
        self.game = rules.Game(width, UNITS, random.randrange(1, 2**31))
        self._mouse_goal = None
        self._debt = 0.0

    def _place(self) -> tuple[float, float, float]:
        """The size of a unit and where the game starts, inside the window."""
        cell = min(self.width() / self.game.width, self.height() / self.game.height)
        return cell, (self.width() - cell * self.game.width) / 2, (self.height() - cell * self.game.height) / 2

    def _tick(self) -> None:
        now = time.perf_counter()
        passed, self._before = min(0.1, now - self._before), now
        window = self.window()
        if window.isMinimized() or not window.isActiveWindow():
            self.pause("Pausado")
        if self.paused:
            return
        self._clock += passed
        self._shake = max(0.0, self._shake - passed * 2.2)
        self._red = max(0.0, self._red - passed * 1.4)
        if self.phase == "omen":
            self._tell_omen()
        elif self.phase == "play":
            self._play(passed)
        self.update()

    def _tell_omen(self) -> None:
        for when, name in ((0.9, "awaken"),):
            if self._clock > when and name not in self._said:
                self._said.add(name)
                self.noise.play(name)
        for when, text in LINES:
            if self._clock > when and text not in self._said:
                self._said.add(text)
                self.noise.say(text)
        if self._clock > 3.6 and "shake" not in self._said:
            self._said.add("shake")
            self._shake = 1.0
        if self._clock >= OMEN:
            self._begin()

    def _play(self, passed: float) -> None:
        game = self.game
        left = {Qt.Key.Key_Left, Qt.Key.Key_A} & self._keys
        right = {Qt.Key.Key_Right, Qt.Key.Key_D} & self._keys
        move = bool(right) - bool(left)
        fire = self._fire or bool({Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_W} & self._keys)
        if move:
            self._mouse_goal = None
        self._debt = min(0.1, self._debt + passed)
        while self._debt >= rules.STEP and not game.over:
            self._debt -= rules.STEP
            game.step(move, fire, self._mouse_goal)
        for name in game.said:
            if name in ("wave", "won", "lost"):
                continue
            self.noise.play(name)
            if name == "hurt":
                self._shake = self._red = 1.0
            elif name == "beam":
                self._shake = max(self._shake, 0.5)
            elif name == "beat":
                self._beat = not self._beat
        if "wave" in game.said and game.wave > 1:
            self.noise.play("scream")
            self._since = self._clock
            self._shake = 0.7
        game.said.clear()
        if game.over:
            self._end("Peguei você." if game.over == "lost" else "Eu volto.")
        elif self._clock > self._next_taunt:
            self._taunt = (random.choice(TAUNTS), self._clock)
            self._next_taunt = self._clock + random.uniform(14, 24)
            self.noise.play("whisper")

    def _end(self, last_words: str) -> None:
        self.phase, self._since = self.game.over, self._clock
        self.best = max(self.best, self.game.score)
        self.noise.stop()
        self.noise.play(self.phase)
        self.noise.say(last_words)
        self._shake = 1.0
        self.again.show()
        self._keys.clear()
        self._fire = False
        self.leave.setFocus()

    def pause(self, reason: str) -> None:
        if not self.paused and self.phase != "leaving":
            self.paused = reason
            self._keys.clear()
            self._fire = False
            self.noise.stop()
            self.update()

    def resume(self) -> None:
        if self.paused:
            self.paused = ""
            self._before = time.perf_counter()
            if self.phase in ("omen", "play"):
                self.noise.play("drone")

    def finish(self) -> None:
        """Leave at once. The page is already below."""
        if self.phase == "leaving":
            return
        self.phase = "leaving"
        self._timer.stop()
        self.noise.stop()
        self.hide()
        try:
            if self._previous and self._previous.isVisible():
                self._previous.setFocus()
        except RuntimeError:
            pass  # That widget no longer exists.
        self.closed.emit(self.best)
        self.close()

    # Keys and mouse

    def _change_sound(self) -> None:
        self.noise.be_quiet(not self.noise.quiet)
        self._show_sound()
        if not self.noise.quiet and self.phase in ("omen", "play"):
            self.noise.play("drone")
        self.setFocus()

    def _show_sound(self) -> None:
        self.mute.setText("Som: não (M)" if self.noise.quiet else "Som: sim (M)")

    def event(self, event) -> bool:
        # The shortcuts of the window do not work during the game.
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        event.accept()
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.finish()
        elif self.paused:
            self.resume()
        elif event.isAutoRepeat():
            return
        elif key == Qt.Key.Key_M:
            self._change_sound()
        elif key == Qt.Key.Key_P:
            self.pause("Pausado")
        elif self.phase == "omen" and key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            self._begin()
        else:
            self._key(key, True)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()
        if not event.isAutoRepeat():
            self._key(event.key(), False)

    def _key(self, key: int, down: bool) -> None:
        (self._keys.add if down else self._keys.discard)(key)

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        """Tab stays inside the game."""
        targets = [item for item in (self.mute, self.leave, self.again) if item.isVisible()]
        if not targets:
            return True
        current = self.window().focusWidget()
        index = targets.index(current) if current in targets else (-1 if forward else 0)
        targets[(index + (1 if forward else -1)) % len(targets)].setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.phase == "play":
            cell, left, _top = self._place()
            self._mouse_goal = (event.position().x() - left) / cell

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.accept()
        if self.paused:
            self.resume()
        elif event.button() == Qt.MouseButton.LeftButton:
            self._mouse(event.position(), True)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()
        self._mouse(event.position(), False)

    def _mouse(self, _place: QPointF, down: bool) -> None:
        self._fire = down and self.phase == "play"

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
            self.setGeometry(watched.rect())
        return False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._scene = self._drawing = self._eye_picture = None
        self._sprites.clear()

    # How it looks

    def _make_scene(self) -> QPixmap:
        """The cave, in blood, darker at the borders. Drawn once for each size."""
        ratio = self.devicePixelRatioF()
        cell = ascii.cell_of(round(15 * ratio))
        columns, rows = int(self.width() * ratio) // cell[0] + 1, int(self.height() * ratio) // cell[1] + 1
        picture = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
        picture.fill(QColor(DARK))
        painter = QPainter(picture)
        painter.setOpacity(0.34)
        painter.drawImage(0, 0, ascii.compose(cave(columns, rows), ascii.rgb("#C8102E"), cell, haze=0.12))
        painter.setOpacity(1)
        shade = QRadialGradient(QPointF(picture.width() / 2, picture.height() * 0.42), max(picture.width(), picture.height()) * 0.62)
        shade.setColorAt(0, QColor(90, 0, 10, 70))
        shade.setColorAt(0.55, QColor(20, 0, 4, 60))
        shade.setColorAt(1, QColor(0, 0, 0, 235))
        painter.fillRect(picture.rect(), shade)
        painter.end()
        picture.setDevicePixelRatio(ratio)
        return picture

    def _look(self) -> None:
        """The eye follows the ship, or the mouse before the game."""
        if self.phase == "play" and self.game:
            goal = self._watch()
        elif self.phase == "omen":
            goal = (0.5 * math.sin(self._clock * 1.7) if self._clock < 2.8 else 0.0), 0.0
        else:
            goal = 0.0, -0.05
        for axis in (0, 1):
            self._gaze[axis] += (goal[axis] - self._gaze[axis]) * 0.3

    def _watch(self) -> tuple[float, float]:
        """Where the eye looks during the game, from -1 to 1."""
        return max(-1.0, min(1.0, (self.game.x - self.game.eye_x) / 60)) * 0.55, -0.2

    def _boss(self) -> bool:
        """The eye itself is the enemy now."""
        return bool(self.game) and self.game.wave == rules.WAVES

    def _lid(self) -> float:
        return 1.0 if not self._boss() or self.game.eye_open() else 0.12

    def _pain(self) -> float:
        return self.game.eye_hurt / 0.25 if self._boss() else 0.0

    def _draw_eye(self, wide: float) -> None:
        ratio = min(1.5, self.devicePixelRatioF())
        # Few and big characters: it must be felt from far away.
        cell = ascii.cell_of(max(8, round(wide * ratio / 62)))
        columns = int(wide * ratio) // cell[0]
        rows = round(columns * cell[0] / 2.15 / cell[1])
        if self._drawing is None or self._drawing.shape != (rows, columns):
            self._drawing = eye.EyeDrawing(columns, rows, cell)
        self._look()
        lid, level = 1.0, 0.3 + 0.3 * math.sin(self._clock * 2.1)
        if self.phase == "omen":
            lid = max(0.02, min(1.0, (self._clock - 0.9) / 1.1))
        elif self.phase == "won":
            lid = max(0.02, 1 - (self._clock - self._since) / 1.6)
        elif self.phase == "play":
            lid = self._lid()
        light, signs, warm = self._drawing.draw(
            eye.RAGE, eye.MENACE, self._clock, self._clock * 0.9, (self._gaze[0], self._gaze[1]), lid, level
        )
        first, second = ascii.rgb(BLOOD), ascii.rgb(FIRE)
        heat = np.clip((light - 0.55) * 1.6 + warm * 0.4, 0, 1) * 0.8 + self._pain() * 0.2
        ink = first + (second - first) * np.clip(heat, 0, 1)[:, :, None]
        self._eye_picture = ascii.compose(light, ink, cell, signs, haze=0.12)
        self._eye_light = ascii.glow(light, ink)

    def _eye_place(self) -> QRectF:
        """Where the eye is: it leaves its corner, grows and stays at the top."""
        wide = min(self.width() * 0.52, self.height() * 0.40 * 2.15)
        middle = QPointF(self.width() / 2, self.height() * 0.27)
        if self.phase == "omen":
            wide = min(self.width() * 0.80, self.height() * 0.62 * 2.15)
            middle.setY(self.height() * 0.42)
            part = max(0.0, min(1.0, (self._clock - 0.7) / 2.0))
            part = part * part * (3 - 2 * part)
            wide = self._start.width() + (wide - self._start.width()) * part
            middle = self._start.center() + (middle - self._start.center()) * part
            if self._clock > OMEN - 0.6:  # Back to its place in the game.
                end = min(1.0, (self._clock - OMEN + 0.6) / 0.6)
                wide += (min(self.width() * 0.52, self.height() * 0.40 * 2.15) - wide) * end
                middle += (QPointF(self.width() / 2, self.height() * 0.27) - middle) * end
        elif self._boss():
            wide, middle = self._boss_place()
        return QRectF(middle.x() - wide / 2, middle.y() - wide / 4.3, wide, wide / 2.15)

    def _boss_place(self) -> tuple[float, QPointF]:
        cell, left, top = self._place()
        return self.game.eye_half * 2.6 * cell, QPointF(left + self.game.eye_x * cell, top + self.game.eye_y * cell)

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._scene is None:
            self._scene = self._make_scene()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        still = not motion.on()
        if self._shake and not still:
            power = self._shake**2 * 7
            painter.fillRect(self.rect(), QColor(DARK))
            painter.translate(math.sin(self._clock * 61) * power, math.cos(self._clock * 47) * power)
        painter.drawPixmap(0, 0, self._scene)
        if self.phase == "omen":
            self._tear_page(painter)
        self._paint_eye(painter)
        if self.game and self.phase in ("play", "won", "lost"):
            self._paint_game(painter)
        if self._red:
            painter.fillRect(self.rect(), QColor(190, 0, 10, round(90 * self._red)))
        painter.resetTransform()
        self._paint_words(painter)

    def _tear_page(self, painter: QPainter) -> None:
        """The page gets red, comes apart in strips and falls into the dark."""
        part = max(0.0, min(1.0, (self._clock - 0.2) / 3.0))
        if part >= 1:
            return
        apart = max(0.0, (part - 0.25) / 0.75)
        ratio = self._below.devicePixelRatio()
        strips = 26
        tall = self.height() / strips
        self._tear.seed(int(self._clock * 5))  # Five changes a second, only of place.
        painter.setOpacity(1 - apart**2)
        for number in range(strips):
            aside = self._tear.uniform(-1, 1) ** 3 * 160 * part + (1 if number % 2 else -1) * apart**3 * self.width() * 0.5
            down = apart**2 * tall * number * 0.5
            source = QRectF(0, number * tall * ratio, self.width() * ratio, tall * ratio)
            painter.drawPixmap(QRectF(aside, number * tall + down, self.width(), tall + 1), self._below, source)
        painter.setOpacity(1)
        # The colours of the page turn to blood, and the dark parts stay dark.
        other = round(255 - 215 * min(1.0, part * 2.2))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        painter.fillRect(self.rect(), QColor(255, other, other))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _paint_eye(self, painter: QPainter) -> None:
        place = self._eye_place()
        if self._eye_picture is None or not 0 <= self._clock - self._eye_at < EYE_EVERY:
            self._draw_eye(max(120.0, place.width()))
            self._eye_at = self._clock
        strength = 1.0 if self.phase != "play" or self._boss() else 0.62  # In the first waves it only watches.
        if self.phase == "won":
            strength = max(0.0, 1 - (self._clock - self._since) / 2.2)
        breath = 0.32 + 0.10 * math.sin(self._clock * 2.1)
        painter.setOpacity(strength * breath)
        around = place.adjusted(-place.width() * 0.08, -place.height() * 0.12, place.width() * 0.08, place.height() * 0.12)
        painter.drawImage(around, self._eye_light)
        painter.setOpacity(strength)
        painter.drawImage(place, self._eye_picture)
        painter.setOpacity(1)

    def _sprite(self, rows: tuple[str, ...], color: str, cell: float) -> QPixmap:
        key = rows, color
        if key not in self._sprites:
            self._sprites[key] = sprite(rows, color, cell, self.devicePixelRatioF())
        return self._sprites[key]

    def _paint_game(self, painter: QPainter) -> None:
        game = self.game
        cell, left, top = self._place()

        def put(rows, color: str, x: float, y: float) -> None:
            picture = self._sprite(rows, color, cell)
            size = picture.deviceIndependentSize()
            painter.drawPixmap(QPointF(left + x * cell - size.width() / 2, top + y * cell - size.height() / 2), picture)

        if game.beam_at >= 0:
            x = left + game.beam_x * cell
            start = top + (game.eye_y if game.wave == rules.WAVES else self.height() * 0.27 / cell) * cell
            if game.beam_at < rules.CHARGE:
                painter.fillRect(QRectF(x - 1, start, 2, self.height()), QColor(255, 60, 40, round(60 + 150 * game.beam_at / rules.CHARGE)))
            else:
                for wide, color in ((3.4, QColor(255, 20, 20, 90)), (2.2, QColor(255, 60, 30, 190)), (0.9, QColor(BONE))):
                    painter.fillRect(QRectF(x - wide * cell, start, wide * 2 * cell, self.height()), color)
        for bit in game.bits:
            put((("", ".", "+", "#")[bit.life],), "#B04A4A", bit.x, bit.y)
        for minion in game.minions:
            color = (BLOOD, "#FF5A4A", FIRE)[minion.kind]
            put(rules.MINIONS[minion.kind][game.frame], color, minion.x, minion.y)
        for shot in game.shots:
            put(("|", "|"), SHIP, shot.x, shot.y)
        for shot in game.spits:
            put(("(@)",), FIRE, shot.x, shot.y)
        for x, y, when in game.booms:
            age = (game.clock - when) / 0.45
            reach = 1 + age * 6
            painter.setOpacity(1 - age)
            for number in range(8):
                turn = number * math.pi / 4 + x
                put((("*", "#", "+", "x")[number % 4],), BONE if number % 2 else FIRE, x + math.cos(turn) * reach, y + math.sin(turn) * reach)
            painter.setOpacity(1)
        if game.over != "lost":
            painter.setOpacity(0.45 + 0.25 * math.cos(game.safe * 9) if game.safe else 1.0)
            put(rules.SHIP, SHIP, game.x, game.y)
            painter.setOpacity(1)

    def _write(self, painter: QPainter, text: str, y: float, pixels: float, color: str, strength: float = 1.0) -> None:
        painter.setFont(mono(pixels))
        area = QRectF(0, y - pixels, self.width(), pixels * 2)
        for dx, dy, light in ((-2, 0, 0.25), (2, 0, 0.25), (0, 2, 0.25), (0, 0, 1.0)):
            painter.setOpacity(strength * light)
            painter.setPen(QColor(color if not (dx or dy) else BLOOD))
            painter.drawText(area.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, text)
        painter.setOpacity(1)

    def _plate(self, head: str) -> QRectF:
        wide = QFontMetricsF(mono(13)).horizontalAdvance(head) + 20
        return QRectF(14.5, 12.5, min(wide, self.width() - 230), 31)

    def _score(self) -> str:
        game = self.game
        return f"      vidas {'♥' * game.lives or '-'}      onda {game.wave} de {rules.WAVES}      {game.score} pontos"

    def _paint_words(self, painter: QPainter) -> None:
        tall = self.height()
        if self.paused:
            painter.fillRect(self.rect(), QColor(5, 0, 1, 170))
        # Always there, so that nobody takes it for a real warning, and on a plate, so that the page below never mixes with it.
        painter.setFont(mono(13))
        head = "MODO AMEAÇA · é só um jogo"
        if self.game:
            head += self._score()
            if self.best:
                head += f"      recorde {self.best}"
        plate = self._plate(head)
        painter.fillRect(plate, QColor(DARK))
        painter.setPen(QColor(BLOOD))
        painter.drawRect(plate)
        painter.setPen(QColor(BONE))
        painter.drawText(plate.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, head)
        if self.paused:
            self._write(painter, self.paused.upper(), tall * 0.46, 44, BONE)
            self._write(painter, "aperte uma tecla para continuar", tall * 0.54, 17, BONE)
            return
        if self.phase == "omen":
            for when, text in LINES:
                age = self._clock - when
                if 0 <= age < 2.3:
                    seen = text[: int(age * 26)]
                    self._write(painter, seen, tall * 0.84, tall * 0.048, BONE, min(1.0, (2.3 - age) * 3))
        elif self.phase == "play":
            self._paint_titles(painter)
        elif self.phase in ("won", "lost"):
            won = self.phase == "won"
            self._write(painter, self.VICTORY if won else "PEGUEI VOCÊ", tall * 0.52, tall * 0.085, BONE if won else BLOOD)
            line = f"{self.game.score} pontos"
            if self.game.score and self.game.score >= self.best:
                line += ", seu recorde"
            self._write(painter, line, tall * 0.61, 20, BONE)

    def _paint_titles(self, painter: QPainter) -> None:
        tall, age = self.height(), self._clock - self._since
        if age < 2.4:
            title = {1: "DEFENDA-SE", 2: "ELES SÃO MUITOS", 3: "OLHE NOS MEUS OLHOS"}[self.game.wave]
            self._write(painter, title, tall * 0.68, tall * 0.075, BLOOD if self.game.wave > 1 else BONE, min(1.0, (2.4 - age) * 2))
            if self.game.wave == 1:
                self._write(painter, "setas ou mouse para mover, espaço ou clique para atirar", tall * 0.75, 17, BONE)
            elif self.game.wave == rules.WAVES:
                self._write(painter, "ela só se machuca de olho aberto", tall * 0.75, 17, BONE)
        text, when = self._taunt
        if text and self._clock - when < 2.6:
            self._write(painter, text, tall * 0.49, 22, FIRE, min(1.0, (2.6 - self._clock + when) * 1.5) * 0.8)

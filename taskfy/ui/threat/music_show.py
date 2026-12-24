"""The music game on the screen: the notes come out of the eye and go down to the keys of the user."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF

from taskfy.ui.threat import music
from taskfy.ui.threat.band import Band
from taskfy.ui.threat.show import BLOOD, BONE, FIRE, SHIP, ThreatShow, mono

COLORS = (SHIP, FIRE, "#FF5A6E", BONE)
KEYS = {
    Qt.Key.Key_D: 0, Qt.Key.Key_F: 1, Qt.Key.Key_J: 2, Qt.Key.Key_K: 3,
    Qt.Key.Key_Left: 0, Qt.Key.Key_Down: 1, Qt.Key.Key_Up: 2, Qt.Key.Key_Right: 3,
}  # fmt: skip
LETTERS = "DFJK"
NOTE = (" .#####. ", "(#######)", " `#####' ")
PAD = (" ._____. ", "|       |", " `-----' ")
FAR = 0.36  # The size of what is far away, beside what is near.
BACK = 1.5  # Seconds that the song goes back after a pause.
WORDS = {"perfect": ("PERFEITO", BONE), "good": ("BOM", SHIP), "miss": ("PASSOU", BLOOD), "stray": ("ERROU", BLOOD), "let go": ("SOLTOU", FIRE), "kept": ("PERFEITO", BONE)}


def bar(part: float, size: int = 10) -> str:
    full = math.ceil(max(0.0, min(1.0, part)) * size)
    return f"[{'#' * full}{'.' * (size - full)}]"


class MusicShow(ThreatShow):
    VICTORY = "ELA FOI DERROTADA"

    def _prepare(self) -> None:
        self.setAccessibleName("Modo ameaça, um jogo de música. Esc sai.")
        self._band = Band(self)
        self._songs = random.sample(music.SONGS, len(music.SONGS))
        self._ready = False  # The song takes a moment to be made.
        self._moment = -music.LEAD_IN  # Of the song, at `_mark`.
        self._mark = time.perf_counter()
        self._bursts: list[tuple[int, float, str]] = []  # Column, when, and its color.
        self._word = ("", BONE, -9.0)
        self._mouse_lane: int | None = None
        self._ache = 0.0
        self._load()

    def _load(self) -> None:
        self._ready = False
        song = self._songs[0]

        def ready() -> None:
            self._ready = True
            if self.phase == "play" and not self.paused:
                self._play_from(-music.LEAD_IN)

        if self.noise.volume:
            self._band.prepare(song, ready)
        else:
            self._ready = True

    def _start_game(self) -> None:
        if self.game:  # Again, with the next song.
            self._songs.append(self._songs.pop(0))
            self._load()
        self.game = music.MusicGame(self._songs[0])
        self._bursts.clear()
        self._word = ("", BONE, -9.0)
        if self._ready:
            self._play_from(-music.LEAD_IN)

    def _begin(self) -> None:
        super()._begin()
        self.noise.stop()  # The low sound of the beginning does not mix with the song.

    # The time of the song

    def _play_from(self, moment: float) -> None:
        self._moment, self._mark = moment, time.perf_counter()
        self._band.start(self.game.song, moment, 0.0 if self.noise.quiet else self.noise.volume)

    def _now(self) -> float:
        return self._moment + time.perf_counter() - self._mark if self._ready else -music.LEAD_IN

    def _follow(self) -> None:
        """The sound decides the time. Small differences are corrected slowly, so that the notes never jump."""
        heard = self._band.heard()
        if heard is not None and self._ready:
            late = heard - self._now()
            self._moment += late if abs(late) > 0.25 else late * 0.06

    def _play(self, passed: float) -> None:
        game = self.game
        self._follow()
        game.advance(self._now())
        self._ache = max(0.0, self._ache - passed * 4)
        self._react()
        if game.over:
            self._band.stop()
            self._end("Peguei você." if game.over == "lost" else "Não. A minha música acabou.")

    def _react(self) -> None:
        for name in self.game.said:
            if name in WORDS:
                self._word = (*WORDS[name], self._clock)
            if name in ("miss", "stray"):
                self.noise.play("clang")
                self._red = max(self._red, 0.45)
                self._shake = max(self._shake, 0.35)
            if name in ("miss", "let go"):
                self._band.melody(False)
            elif name in ("perfect", "good"):
                self._band.melody(True)
                self._ache = 1.0
        self.game.said.clear()

    def pause(self, reason: str) -> None:
        super().pause(reason)
        if self.paused and self.phase == "play" and self.game:
            self._moment, self._mark = self._now(), time.perf_counter()
            for lane in list(self.game.held):
                self.game.release(lane, self._moment)
            self._band.stop()

    def resume(self) -> None:
        was = self.paused
        super().resume()
        if was and self.phase == "play":
            self.noise.stop()
            if self._ready:
                self._play_from(max(-music.LEAD_IN, self._moment - BACK))

    def finish(self) -> None:
        self._band.stop()
        super().finish()

    def _change_sound(self) -> None:
        super()._change_sound()
        if self.phase == "play":
            self.noise.stop()
            if self._ready and not self.paused:
                self._band.set_volume(0.0 if self.noise.quiet else self.noise.volume)
                if not self.noise.quiet and self._band.heard() is None:  # It began without sound.
                    self._play_from(self._now())

    # Keys and mouse

    def _hit(self, lane: int, down: bool) -> None:
        if self.phase != "play" or not self._ready:
            return
        if down:
            if self.game.press(lane, self._now()):
                self._bursts.append((lane, self._clock, COLORS[lane]))
        else:
            self.game.release(lane, self._now())
        self._react()

    def _key(self, key: int, down: bool) -> None:
        super()._key(key, down)
        if (lane := KEYS.get(key)) is not None:
            self._hit(lane, down)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def _mouse(self, place: QPointF, down: bool) -> None:
        if not down:
            if self._mouse_lane is not None:
                self._hit(self._mouse_lane, False)
            self._mouse_lane = None
            return
        lane = math.floor((place.x() - self.width() / 2) / self._board() * music.LANES + music.LANES / 2)
        if 0 <= lane < music.LANES:
            self._mouse_lane = lane
            self._hit(lane, True)

    # How it looks

    def _board(self) -> float:
        """The width of the four columns where the notes are played."""
        return min(self.width() * 0.8, self.height() * 0.86)

    def _spot(self, column: float, ahead: float) -> tuple[QPointF, float]:
        """Where a note is, `ahead` seconds before its moment, and its size. Columns go from 0 to 4."""
        part = max(0.0, 1 - ahead / music.AHEAD)
        part = part**1.35
        size = FAR + (1 - FAR) * part
        x = self.width() / 2 + (column / music.LANES - 0.5) * self._board() * size
        return QPointF(x, self.height() * (0.29 + 0.57 * part)), size

    def _watch(self) -> tuple[float, float]:
        following = next((note for note in self.game.notes if not note.state), None)
        return ((following.lane - 1.5) * 0.3 if following else 0.0), 0.25

    def _boss(self) -> bool:
        return False

    def _lid(self) -> float:
        return 1 - 0.5 * self.game.progress()  # She gets weaker as the song goes on.

    def _pain(self) -> float:
        return self._ache

    def _score(self) -> str:
        game = self.game
        text = f"   você {bar(game.energy / music.ENERGY)}   ela {bar(1 - game.progress())}   {game.score} pontos"
        return text + (f" x{game.times()}" if game.times() > 1 else "")

    def _pressed(self, lane: int) -> bool:
        return self._mouse_lane == lane or any(KEYS.get(key) == lane for key in self._keys)

    def _paint_game(self, painter: QPainter) -> None:
        if self.phase != "play":
            return
        game, now = self.game, self._now()
        cell = self._board() / music.LANES / 10
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        far, near = [self._spot(column, music.AHEAD)[0] for column in (0, 4)], [self._spot(column, -0.35)[0] for column in (0, 4)]
        shade = QLinearGradient(0, far[0].y(), 0, near[0].y())
        shade.setColorAt(0, QColor(10, 0, 3, 0))
        shade.setColorAt(0.35, QColor(10, 0, 3, 190))
        shade.setColorAt(1, QColor(10, 0, 3, 225))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shade)
        painter.drawPolygon(QPolygonF([far[0], far[1], near[1], near[0]]))
        beat = 4 * music.step_of(game.song)
        first = math.ceil(now / beat)
        for number in range(first, first + math.ceil(music.AHEAD / beat) + 1):
            if 0 <= (ahead := number * beat - now) < music.AHEAD:
                strength = round((1 - ahead / music.AHEAD) * (150 if number % 4 == 0 else 70))
                painter.setPen(QPen(QColor(255, 60, 40, strength), 1.5))
                painter.drawLine(self._spot(0, ahead)[0], self._spot(4, ahead)[0])
        for column in range(music.LANES + 1):
            painter.setPen(QPen(QColor(255, 40, 30, 110), 1.2))
            painter.drawLine(self._spot(column, music.AHEAD)[0], self._spot(column, -0.35)[0])

        def put(rows, color: str, column: float, ahead: float, grow: float = 1.0) -> None:
            picture = self._sprite(rows, color, cell)
            middle, size = self._spot(column, ahead)
            wide, tall = (value * size * grow for value in picture.deviceIndependentSize().toTuple())
            painter.drawPixmap(QRectF(middle.x() - wide / 2, middle.y() - tall / 2, wide, tall), picture, QRectF(picture.rect()))

        for lane in range(music.LANES):
            down = self._pressed(lane)
            if down:
                light = QColor(COLORS[lane])
                light.setAlpha(46)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(light)
                painter.drawPolygon(QPolygonF([self._spot(lane + side, ahead)[0] for side, ahead in ((0, 1.0), (1, 1.0), (1, 0), (0, 0))]))
            painter.setOpacity(1.0 if down else 0.6)
            put(PAD, COLORS[lane], lane + 0.5, 0.0)
            middle, _ = self._spot(lane + 0.5, 0.0)
            painter.setFont(mono(cell * 2.4))
            painter.setPen(QColor(BONE))
            painter.drawText(QRectF(middle.x() - 40, middle.y() - 40, 80, 80), Qt.AlignmentFlag.AlignCenter, LETTERS[lane])
            painter.setOpacity(1)
        for note in reversed(game.notes):  # The near ones stay in front.
            ahead = note.time - now
            end = ahead + note.long
            if ahead > music.AHEAD or end < -0.3 or note.state == "hit":
                continue
            lost = note.state in ("missed", "let go")
            painter.setOpacity(0.3 if lost else 1.0)
            if note.long:
                start, stop = (0.0 if note.state == "held" else ahead), min(end, music.AHEAD)
                if stop > start:
                    trail = QColor(COLORS[note.lane])
                    trail.setAlpha(200 if note.state == "held" else 120)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(trail)
                    sides = ((0.36, start), (0.64, start), (0.64, stop), (0.36, stop))
                    painter.drawPolygon(QPolygonF([self._spot(note.lane + side, when)[0] for side, when in sides]))
            if not lost or ahead > -0.3:
                put(NOTE, COLORS[note.lane], note.lane + 0.5, 0.0 if note.state == "held" else ahead)
        self._bursts = [one for one in self._bursts if self._clock - one[1] < 0.35]
        for lane, when, color in self._bursts:
            age = (self._clock - when) / 0.35
            painter.setOpacity((1 - age) * 0.8)
            put(NOTE, color, lane + 0.5, 0.0, 1 + 0.5 * age)
        painter.setOpacity(1)

    def _paint_titles(self, painter: QPainter) -> None:
        tall, now = self.height(), self._now()
        if now < 0.6:
            strength = min(1.0, (0.6 - now) * 2)
            self._write(painter, self.game.song["name"].upper(), tall * 0.56, tall * 0.075, BONE, strength)
            self._write(painter, "aperte D F J K, ou as setas, quando a nota chegar embaixo", tall * 0.64, 17, BONE, strength)
            self._write(painter, "se a música chegar ao fim, ela perde", tall * 0.68, 17, FIRE, strength)
            return
        text, color, when = self._word
        if self._clock - when < 0.6:
            self._write(painter, text, tall * 0.955, 26, color, min(1.0, (0.6 - self._clock + when) * 4))
        if self.game.combo >= 5:
            font = QFont(mono(tall * 0.05))
            painter.setFont(font)
            painter.setPen(QColor(BONE))
            left = self.width() / 2 + self._board() * 0.5
            painter.drawText(QRectF(left, tall * 0.6, self.width() - left, tall * 0.08), Qt.AlignmentFlag.AlignCenter, str(self.game.combo))
            painter.setFont(mono(13))
            painter.drawText(QRectF(left, tall * 0.67, self.width() - left, 20), Qt.AlignmentFlag.AlignCenter, "seguidas")

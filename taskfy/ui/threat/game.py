"""The rules of the spaceship game, without any drawing. The phone repeats them in `celular/src/ameaca/jogo.js`.

A unit is the width of one character. The world always moves in steps of `STEP` seconds and the luck comes from a seed,
so that a test can play the same game in both programs.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

STEP = 1 / 60
TALL = 1.8  # The height of a character.
LIVES = 3
WAVES = 3  # The last one is the eye itself.
SHIP = ("   ^   ", "  /#\\  ", " /###\\ ", "<=#H#=>")
MINIONS = (
    ((" .---. ", "<( O )>", " `vvv' "), (" .---. ", "<( o )>", " /v^v\\ ")),
    ((" .===. ", " |x x| ", " `HHH' "), (" .===. ", " |X X| ", " 'HHH` ")),
    (("/\\ _ /\\", "\\(@Y@)/", " /VVV\\ "), ("\\/ _ \\/", "/(@Y@)\\", " \\VVV/ ")),
)
SHIP_SIZE = (7.0, 4 * TALL)
MINION_SIZE = (7.0, 3 * TALL)
POINTS = (10, 20, 30)
SHOT_EVERY = 0.27
SAFE = 1.8  # Seconds without being hurt again.
BOSS_LIFE = 28
CHARGE, BEAM = 1.15, 0.45  # The warning line comes first, so there is always time to leave.
BEAM_HALF = 3.0


@dataclass
class Minion:
    x: float
    y: float
    kind: int


@dataclass
class Shot:
    x: float
    y: float
    dx: float
    dy: float


@dataclass
class Bit:
    """One character of a wall."""

    x: float
    y: float
    life: int = 3


class Game:
    def __init__(self, width: float, height: float, seed: int = 1):
        self.width, self.height = width, height
        self.seed = seed & 0x7FFFFFFF
        self.score = 0
        self.lives = LIVES
        self.wave = 0
        self.over = ""  # won or lost
        self.x = width / 2
        self.y = height - 7.0  # The middle of the ship.
        self.safe = 0.0
        self.clock = 0.0
        self.said: list[str] = []  # What happened, for the sounds and the shakes. Whoever shows the game empties it.
        self.shots: list[Shot] = []
        self.spits: list[Shot] = []
        self.booms: list[tuple[float, float, float]] = []  # Where and when.
        self.bits: list[Bit] = []
        self.minions: list[Minion] = []
        self._reload = 0.0
        self._next_wave()

    def _luck(self) -> float:
        self.seed = (self.seed * 1103515245 + 12345) & 0x7FFFFFFF
        return self.seed / 0x80000000

    # Waves

    def _next_wave(self) -> None:
        self.wave += 1
        self.spits.clear()
        self.minions.clear()
        self.beam_at = -1.0  # Seconds of the beam: below CHARGE it is only the warning.
        self.beam_x = self.width / 2
        self.beam_wait = 7.0
        self.eye_x, self.eye_y = self.width / 2, self.height * 0.25
        self.eye_half = min(24.0, self.width * 0.33)  # Half of its width.
        self.eye_life = BOSS_LIFE if self.wave == WAVES else 0
        self.eye_clock = 0.0
        self.eye_hurt = 0.0
        self._way = 1
        self._march = 0.8
        self.frame = 0
        self._spit = 1.6
        if self.wave < WAVES:
            columns = max(4, min(9, int((self.width - 14) // 9.5)))
            rows = 2 + self.wave
            left = self.width / 2 - (columns - 1) * 9.5 / 2
            top = self.height * 0.36
            for row in range(rows):
                kind = (2, 1, 0, 0)[row]
                self.minions += [Minion(left + column * 9.5, top + row * 7.0, kind) for column in range(columns)]
        self._total = max(1, len(self.minions))
        self._build_walls()
        self.said.append("wave")

    def _build_walls(self) -> None:
        self.bits.clear()
        count = 4 if self.width >= 110 else 3
        top = self.height - 21.0
        for wall in range(count):
            middle = self.width * (wall + 0.5) / count
            for row, text in enumerate((" ##### ", "#######", "##   ##")):
                self.bits += [Bit(middle - 3 + column, top + row * TALL) for column, mark in enumerate(text) if mark == "#"]

    # One step

    def eye_open(self) -> bool:
        """The eye of the last wave can only be hurt while it is open."""
        return self.eye_clock % 4.0 < 2.8

    def step(self, move: float, fire: bool, goal: float | None = None) -> None:
        """`move` goes from -1 to 1. `goal` is where a finger or the mouse wants the ship."""
        if self.over:
            return
        self.clock += STEP
        self.safe = max(0.0, self.safe - STEP)
        speed = 62.0 * STEP
        if goal is not None and not move:
            self.x += max(-speed * 1.6, min(speed * 1.6, goal - self.x))
        else:
            self.x += max(-1.0, min(1.0, move)) * speed
        self.x = max(4.0, min(self.width - 4.0, self.x))
        self._reload -= STEP
        if fire and self._reload <= 0:
            self._reload = SHOT_EVERY
            self.shots.append(Shot(self.x, self.y - 4.0, 0.0, -95.0))
            self.said.append("shot")
        for flying in (self.shots, self.spits):
            for shot in flying:
                shot.x += shot.dx * STEP
                shot.y += shot.dy * STEP
        self.shots = [shot for shot in self.shots if shot.y > 4]
        self.spits = [shot for shot in self.spits if shot.y < self.height and 0 < shot.x < self.width]
        self.booms = [boom for boom in self.booms if self.clock - boom[2] < 0.45]
        self._move_beam()
        if self.wave < WAVES:
            self._move_minions()
        else:
            self._move_eye()
        if not self.over:
            self._touch()

    def _move_minions(self) -> None:
        self._march -= STEP
        if self._march <= 0:
            left = len(self.minions) / self._total
            self._march = 0.09 + 0.55 * left
            self.frame ^= 1
            self.said.append("beat")
            edge = max((minion.x * self._way for minion in self.minions), default=0.0)
            limit = self.width - 5.0 if self._way > 0 else -5.0
            if edge + 1.7 > limit:
                self._way = -self._way
                for minion in self.minions:
                    minion.y += 2.6
            else:
                for minion in self.minions:
                    minion.x += 1.7 * self._way
        self._spit -= STEP
        if self._spit <= 0 and self.minions:
            self._spit = 0.55 + 1.1 * self._luck()
            who = self.minions[int(self._luck() * len(self.minions))]
            self._aim(who.x, who.y + 3, 34.0, 0.35)
        if any(minion.y > self.height - 23.0 for minion in self.minions):
            self._lose()

    def _move_eye(self) -> None:
        angry = self.eye_life <= BOSS_LIFE / 2
        self.eye_clock += STEP * (1.35 if angry else 1.0)
        self.eye_hurt = max(0.0, self.eye_hurt - STEP)
        # It goes from side to side, as a triangle that never stops.
        part = (self.eye_clock * 0.11 + 0.25) % 1
        reach = max(0.0, self.width / 2 - self.eye_half - 4.0)
        self.eye_x = self.width / 2 + reach * (4 * abs(part - 0.5) - 1)
        self._spit -= STEP
        if self._spit <= 0 and self.eye_open():
            self._spit = 0.75 if angry else 1.1
            for lean in (-0.4, 0.0, 0.4):
                self._aim(self.eye_x, self.eye_y + 8, 40.0, 1.0, lean)

    def _aim(self, x: float, y: float, speed: float, how_much: float, lean: float = 0.0) -> None:
        dx, dy = (self.x - x) * how_much, max(1.0, self.y - y)
        far = hypot(dx, dy)
        self.spits.append(Shot(x, y, speed * (dx / far + lean), speed * dy / far))
        self.said.append("spit")

    def _move_beam(self) -> None:
        if self.beam_at < 0:
            self.beam_wait -= STEP
            if self.beam_wait <= 0:
                self.beam_at, self.beam_x = 0.0, self.x
                self.said.append("charge")
            return
        before = self.beam_at
        self.beam_at += STEP
        if before < CHARGE <= self.beam_at:
            self.said.append("beam")
            self.bits = [bit for bit in self.bits if abs(bit.x - self.beam_x) > BEAM_HALF]
        if self.beam_at > CHARGE + BEAM:
            self.beam_at = -1.0
            self.beam_wait = (4.5 if self.wave == WAVES else 7.0) + 3.0 * self._luck()

    def _touch(self) -> None:
        """Everything that hits something."""
        flying = []
        for shot in self.shots:
            if not (self._hits_wall(shot) or self._hits_enemy(shot)):
                flying.append(shot)
        self.shots = flying
        falling = []
        for shot in self.spits:
            if self._hits_wall(shot):
                continue
            if abs(shot.x - self.x) < 3.0 and abs(shot.y - self.y) < 3.0:
                self._hurt()
                continue
            falling.append(shot)
        self.spits = falling
        if self.beam_at >= CHARGE and abs(self.x - self.beam_x) < BEAM_HALF + 2.5:
            self._hurt()
        if self.wave < WAVES:
            if not self.minions and not self.over:
                self._next_wave()
        elif self.eye_life <= 0 and not self.over:
            self.over = "won"
            self.score += 500 + 100 * self.lives
            self.said.append("won")

    def _hits_wall(self, shot: Shot) -> bool:
        for bit in self.bits:
            if abs(bit.x - shot.x) < 0.9 and abs(bit.y - shot.y) < 1.2:
                bit.life -= 1
                if bit.life <= 0:
                    self.bits.remove(bit)
                return True
        return False

    def _hits_enemy(self, shot: Shot) -> bool:
        for minion in self.minions:
            if abs(minion.x - shot.x) < 3.6 and abs(minion.y - shot.y) < 2.7:
                self.minions.remove(minion)
                self.score += POINTS[minion.kind]
                self.booms.append((minion.x, minion.y, self.clock))
                self.said.append("boom")
                return True
        if self.wave == WAVES and hypot((shot.x - self.eye_x) / self.eye_half, (shot.y - self.eye_y) / (self.eye_half * 0.45)) < 1:
            if self.eye_open():
                self.eye_life -= 1
                self.eye_hurt = 0.25
                self.score += 15
                self.booms.append((shot.x, shot.y, self.clock))
                self.said.append("boom")
            else:
                self.said.append("clang")
            return True
        return False

    def _hurt(self) -> None:
        if self.safe > 0 or self.over:
            return
        self.lives -= 1
        self.safe = SAFE
        self.booms.append((self.x, self.y, self.clock))
        self.said.append("hurt")
        if self.lives <= 0:
            self._lose()

    def _lose(self) -> None:
        self.over = "lost"
        self.said.append("lost")

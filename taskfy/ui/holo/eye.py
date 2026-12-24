"""The drawing of the eye that stands for the AI agents. Only numbers: the widget is in `agent_eye.py`."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from taskfy.ui.holo.ascii import sign

IDLE, LISTENING, THINKING, SPEAKING, WAITING, ERROR = "idle", "listening", "thinking", "speaking", "waiting", "error"


@dataclass(frozen=True)
class Variation:
    """What makes the eye of one agent different."""

    iris: str  # Shape of the inside: rays, feathers, hexagon or blades.
    pupil: str  # round, slit, hexagon or square.
    role: str  # Colour of the theme.
    shift: float = 0.0  # How far the colour goes to violet, which no theme role has.


VARIATIONS = {
    "": Variation("rays", "round", "primary"),
    "claude": Variation("rays", "round", "primary"),
    "hermes": Variation("feathers", "slit", "secondary"),
    "codex": Variation("hexagon", "hexagon", "accent"),
    "grok": Variation("blades", "square", "primary", 0.75),
}
MENACE = Variation("feathers", "slit", "danger")  # The threat mode.


@dataclass
class Pose:
    """How the eye is at one moment. Each number goes smoothly to the one of the next state."""

    open: float = 0.80  # 0 is closed.
    pupil: float = 0.21
    spin: float = 0.12  # Turns of the outer ring, in radians each second.
    pulse: float = 0.0  # Waves that leave the pupil.
    gather: float = 0.0  # Waves that come into the ring.
    scan: float = 0.0  # The line that reads the inside.
    alarm: float = 0.0  # Lines out of place.
    rage: float = 0.0  # A frown, thorns, veins and what drips.

    def toward(self, other: Pose, part: float) -> Pose:
        return Pose(*(here + (there - here) * part for here, there in zip(vars(self).values(), vars(other).values(), strict=True)))


POSES = {
    IDLE: Pose(),
    LISTENING: Pose(open=1.0, pupil=0.29, spin=0.35, gather=1.0),
    THINKING: Pose(open=0.62, pupil=0.17, spin=1.9, scan=1.0),
    SPEAKING: Pose(open=0.86, pupil=0.22, spin=0.5, pulse=1.0),
    WAITING: Pose(open=1.0, pupil=0.25, spin=0.0),
    ERROR: Pose(open=0.42, pupil=0.12, spin=0.0, alarm=1.0),
}
RAGE = Pose(open=1.0, pupil=0.24, spin=0.9, rage=1.0)


def line(distance: np.ndarray, width: float) -> np.ndarray:
    return np.clip(1 - np.abs(distance) / width, 0, 1)


class EyeDrawing:
    """One size of the eye. What does not move is worked out only once."""

    FROWN = 0.55
    WIDTH = 1.62  # Half of the eye, when half of the height of the picture is 1.
    FEW = 18  # With fewer lines, only the lids, the iris and the pupil can be understood.

    def __init__(self, columns: int, rows: int, cell: tuple[int, int]):
        self.shape = rows, columns
        self.plain = rows < self.FEW
        half = rows * cell[1] / 2 * (1.16 if self.plain else 1)  # Without the instruments the eye fills the picture.
        self.thick = cell[1] / half  # The height of one character.
        self.x, self.y = np.meshgrid(
            ((np.arange(columns) + 0.5) * cell[0] - columns * cell[0] / 2) / half,
            (rows / 2 - np.arange(rows) - 0.5) * cell[1] / half,
        )
        inside = np.clip(1 - (self.x / self.WIDTH) ** 2, 0, 1)
        self.arch = inside**0.85  # From the corner of the eye to the middle.
        self.slope = -np.sign(self.x) * np.abs(self.x) / self.WIDTH**2 * 1.7
        self.within = np.abs(self.x) < self.WIDTH
        self.around = np.hypot(self.x, self.y)
        self.angle = np.arctan2(self.y, self.x)
        self.grain = np.random.default_rng(7).random(self.shape)

    def draw(
        self, pose: Pose, variation: Variation, clock: float, turned: float, gaze: tuple[float, float], lid: float, level: float
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Lights, characters chosen by hand, and how much of the second colour each place has."""
        thick = self.thick
        opened = max(0.0, pose.open * lid)
        upper, lower = 0.86 * opened * self.arch, -0.70 * opened * self.arch
        if pose.rage > 0.02:
            upper = upper * (1 - self.FROWN * pose.rage * np.clip(1 - np.abs(self.x) / 1.1, 0, 1))
        above, below = upper - self.y, self.y - lower
        sees = self.within & (above > 0) & (below > 0)

        # The iris is a ball, so it gets narrower when it looks to the side.
        x = (self.x - gaze[0]) / np.sqrt(max(0.4, 1 - (gaze[0] * 0.55) ** 2))
        y = self.y - gaze[1]
        far, angle = np.hypot(x, y), np.arctan2(y, x)
        iris = 0.60
        light = np.where(sees & (self.grain > 0.72), 0.0 if self.plain else 0.10, 0.0) + np.where(sees, 0.03, 0.0)
        body = self._iris(variation.iris, far / iris, angle, turned, clock)
        edge = self._edge(variation.iris, x, y, far, angle, turned)
        in_iris = edge < iris
        hot = in_iris * np.clip(1 - far / iris, 0, 1) * 0.25
        if pose.rage > 0.02:
            vein = np.abs(np.sin(angle * 5 + 1.7 * np.sin(far * 7))) < 0.16
            light = np.where(sees & vein, light + 0.38 * pose.rage, light)
        shine = 0.42 + body * 0.16 if self.plain else 0.12 + body * (0.30 + 0.28 * far / iris) + hot
        light = np.where(sees & in_iris, shine, light)
        light = np.maximum(light, sees * line(edge - iris, thick * 1.0) * 1.0)
        if pose.pulse > 0.02:
            wave = 0.5 + 0.5 * np.cos((far / iris - clock * 1.5) * np.pi * 4)
            light += sees * in_iris * wave**2 * pose.pulse * (0.12 + 0.55 * level)
        if pose.scan > 0.02:
            place = np.sin(clock * 2.3) * iris
            light += sees * in_iris * line(y - place, thick * 1.1) * 0.75 * pose.scan
        size = pose.pupil * (1.25 if self.plain else 1) + 0.07 * level * (pose.gather + pose.pulse)
        dark = self._pupil(variation.pupil, x, y, far, size)
        light = np.where(sees & (dark < 1), 0.0, light)
        if not self.plain:
            light = np.maximum(light, sees * line((dark - 1) * size, thick * 0.8) * 0.85)
        # The reflection stays where the light is, so the ball seems to turn below it.
        light = np.maximum(light, sees * line(np.hypot(x + 0.19 - gaze[0] * 0.2, y - 0.22), thick * 1.3) * 1.3)

        ring, warm = self._ring(pose, clock, turned, level)
        light = np.where(sees, light, np.maximum(ring, 0))

        # The lids are drawn with characters that follow the curve.
        signs = np.full(self.shape, -1, np.intp)
        for curve, bend in ((upper, 0.86), (lower, -0.70)):
            near = self.within & (np.abs(self.y - curve) <= thick * 0.5)
            slope = self.slope * bend * opened
            if pose.rage > 0.02 and bend > 0:
                slope = slope + np.where(np.abs(self.x) < 1.1, np.sign(self.x) * 0.72 * opened * pose.rage, 0)
            light = np.where(near, 1.0, light)
            flat = "=" if opened < 0.15 else "-"
            marks = np.where(slope > 0.28, sign("/"), np.where(slope < -0.28, sign("\\"), sign(flat)))
            signs = np.where(near, marks, signs)
        crease = 0.86 * opened * self.arch + 0.17
        if not self.plain:
            light = np.maximum(light, self.within * (self.arch > 0.3) * line(self.y - crease, thick * 0.55) * 0.42)
        if pose.rage > 0.02:
            light, signs, warm = self._rage(light, signs, warm, pose.rage, clock, upper, lower)
        if pose.alarm > 0.3:
            light, signs = self._break(light, signs, clock, pose.alarm)
        return light, signs, warm

    def _iris(self, kind: str, far: np.ndarray, angle: np.ndarray, turned: float, clock: float) -> np.ndarray:
        if kind == "rays":
            return (0.5 + 0.5 * np.cos(angle * 12 + turned * 0.6)) ** 2 * np.clip(far * 1.4, 0, 1)
        if kind == "feathers":
            return 0.5 + 0.5 * np.cos(np.abs(np.sin(angle)) * 7 + far * 11 - turned * 0.8)
        if kind == "hexagon":
            return 0.5 + 0.5 * np.cos(far * self._corners(angle + turned * 0.3, 6) * 17)
        return (np.modf((angle - far * 1.5 + turned * 0.5) / np.pi * 4 + 40)[0] > 0.5) * (0.45 + 0.4 * far)

    @staticmethod
    def _corners(angle: np.ndarray, sides: int) -> np.ndarray:
        """How much closer to the centre the side of a polygon is, in each direction."""
        part = 2 * np.pi / sides
        return np.cos((angle % part) - part / 2) / np.cos(part / 2)

    def _edge(self, kind: str, x, y, far, angle, turned) -> np.ndarray:
        return far * (self._corners(angle + turned * 0.3, 6) * 0.95) if kind == "hexagon" else far

    def _pupil(self, kind: str, x, y, far, size: float) -> np.ndarray:
        """Distance from the centre, in which the border of the pupil is 1."""
        if kind == "slit":
            return np.hypot(x / (size * 0.50), y / (size * 1.9))
        if kind == "hexagon":
            return far * self._corners(np.arctan2(y, x) + np.pi / 6, 6) / size
        if kind == "square":
            return (np.abs(x) + np.abs(y)) / (size * 1.25)
        return far / size

    def _ring(self, pose: Pose, clock: float, turned: float, level: float) -> tuple[np.ndarray, np.ndarray]:
        """The instruments around the eye: an arc that turns, marks, and the waves of the voice."""
        around, thick = self.around, self.thick
        turn = (self.angle - turned) / (2 * np.pi)
        arc = line(around - 0.93, thick * 0.6) * (np.modf(turn * 3 + 60)[0] < 0.55) * 0.80
        ticks = line(around - 1.10, thick * 0.6) * (np.modf(-turn * 24 + 480)[0] < 0.35) * 0.50
        light = np.zeros_like(arc) if self.plain else np.maximum(arc, ticks)
        if pose.gather > 0.02:
            bars = np.abs(np.sin(self.angle * 9 + clock * 3)) * np.abs(np.sin(self.angle * 5 - clock * 2))
            reach = np.abs(self.x) - self.WIDTH - 0.08
            wave = np.abs(self.y) < (0.10 + 0.75 * level) * (0.35 + 0.65 * np.abs(np.sin(self.x * 9 - np.sign(self.x) * clock * 6)))
            light = np.maximum(light, (reach > 0) * wave * 0.65 * pose.gather)
            if not self.plain:
                light = np.maximum(light, line(around - 1.10, thick) * bars * pose.gather * 0.8)
        warm = np.clip((around - 0.85) * 4, 0, 1) * 0.55
        return light, warm

    def _rage(self, light, signs, warm, rage: float, clock: float, upper, lower):
        """Thorns over the eye and drops that fall from it."""
        thorn = np.abs((self.x * 2.6 + 0.5) % 1 - 0.5) * 2  # 0 in the middle of each one.
        above = self.y - upper
        spike = self.within & (above > self.thick * 0.5) & (above < 0.42 * rage * self.arch * (1 - thorn))
        light = np.where(spike, 0.75 * (1 - above) + 0.1, light)
        lane = np.floor(self.x * 7)
        chance = np.abs(np.sin(lane * 12.9898) * 43758.5453) % 1
        fallen = (clock * (0.12 + 0.2 * chance) + chance * 5) % 1
        below = lower - self.y
        thin = np.abs(self.x * 7 - lane - 0.5) < max(0.2, self.thick * 2.2)
        drop = self.within & (chance > 0.45) & thin & (below > self.thick * 0.5) & (below < 0.75 * fallen * rage)
        light = np.where(drop, np.clip(0.9 - below, 0.15, 1) * (1 - fallen**3), light)
        signs = np.where(spike, sign("|"), signs)
        return light, signs, np.where(spike | drop, 0.0, warm)

    @staticmethod
    def _break(light: np.ndarray, signs: np.ndarray, clock: float, alarm: float) -> tuple[np.ndarray, np.ndarray]:
        """Some lines jump to the side, as in a signal that fails."""
        moment = np.random.default_rng(int(clock * 6))
        light, signs = light.copy(), signs.copy()
        for row in moment.choice(len(light), max(1, len(light) // 5), replace=False):
            step = int(moment.integers(-4, 5) * alarm)
            light[row], signs[row] = np.roll(light[row], step), np.roll(signs[row], step)
        return light, signs


def variation_for(agent: str) -> Variation:
    return VARIATIONS.get(agent, VARIATIONS[""])

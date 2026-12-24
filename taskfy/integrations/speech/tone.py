"""How her voice is. Apart from robot.py, because the settings use it and numpy is slow to load."""

from __future__ import annotations

from dataclasses import dataclass, replace

MIDDLE = 205.0  # Hertz of the usual voice.


@dataclass(frozen=True, slots=True)
class Tone:
    """The three controls of the user, and whether she is a threat now."""

    speed: int = 100  # Percent, from 50 to 200.
    pitch: int = 50  # From 0 to 100.
    robot: int = 60  # From 0, almost a person, to 100.
    threat: bool = False

    def within(self) -> Tone:
        """What another device or the AI asks for, brought back to what the voice can do."""
        return replace(
            self, speed=max(50, min(200, self.speed)), pitch=max(0, min(100, self.pitch)), robot=max(0, min(100, self.robot))
        )

    @property
    def metal(self) -> float:
        level = max(0, min(100, self.robot)) / 100
        return max(level, 0.55) if self.threat else level

    @property
    def hertz(self) -> float:
        note = MIDDLE * 2 ** ((max(0, min(100, self.pitch)) - 50) / 70)
        return note * 0.5 if self.threat else note

    @property
    def pace(self) -> float:
        rate = max(50, min(200, self.speed)) / 100
        return rate * 0.8 if self.threat else rate

    @property
    def mouth(self) -> float:
        """A bigger mouth has lower resonances."""
        return 0.84 if self.threat else 1.0

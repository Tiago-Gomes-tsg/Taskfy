"""What the keyboard of this computer becomes in the other one. No window and no network, only the rules.

Letters travel as text, so that the two keyboards may have different layouts. The rest travels as the key itself, that
goes down and up when it does here. Ctrl, Alt, Shift and Win go down there only when something needs them, because a
letter written over them would become a shortcut.
"""

from __future__ import annotations

MODIFIERS = ("Control", "Alt", "Shift", "Win")
LOCKS = ("CapsLock", "NumLock", "ScrollLock")  # Text already arrives with their effect.


class Typist:
    def __init__(self):
        self.direct = False  # Games look at the keys and not at the text.
        self._mods: dict[str, bool] = {}  # Held here, and whether they are down there too.
        self._alone: set[str] = set()  # Nothing else was done since they went down.
        self._down: dict[int, str] = {}  # The place in this keyboard and the key that is down there.

    def modifiers(self) -> list[str]:
        return [name for name in MODIFIERS if name in self._mods]

    def hold(self, name: str) -> list[dict]:
        if name in self._mods:
            return []
        self._mods[name] = self.direct
        self._alone.add(name)
        return [{"do": "press", "key": name}] if self.direct else []

    def drop(self, name: str) -> list[dict]:
        there = self._mods.pop(name, None)
        alone = name in self._alone
        self._alone.discard(name)
        if there:
            return [{"do": "release", "key": name}]
        # Alone, Win opens the menu and Alt goes to the menu of the window. AltGr arrives with Ctrl and does nothing.
        if there is False and alone and not self._mods and name in ("Win", "Alt"):
            return [{"do": "key", "key": name, "with": []}]
        return []

    def lean(self) -> list[dict]:
        """Before a click, the wheel or a key: what is held here has to be held there."""
        self._alone.clear()
        missing = [name for name in self.modifiers() if not self._mods[name]]
        self._mods.update(dict.fromkeys(missing, True))
        return [{"do": "press", "key": name} for name in missing]

    def _lift(self) -> list[dict]:
        self._alone.clear()
        there = [name for name in self.modifiers() if self._mods[name]]
        self._mods.update(dict.fromkeys(there, False))
        return [{"do": "release", "key": name} for name in there]

    def press(self, place: int, key: str, text: str) -> list[dict]:
        """`key` is empty for what only exists as text. Repeated while it stays down, as the keyboard does."""
        # AltGr arrives as Ctrl and Alt together.
        writes = text.isprintable() and text and "Win" not in self._mods and ("Control" in self._mods) == ("Alt" in self._mods)
        if writes and key != "Space" and not (self.direct and key):
            return [*self._lift(), {"do": "text", "text": text}]
        if not key or (key in LOCKS and not self.direct):
            return []
        before = self.lean()
        self._down[place] = key
        return [*before, {"do": "press", "key": key}]

    def release(self, place: int) -> list[dict]:
        key = self._down.pop(place, "")
        return [{"do": "release", "key": key}] if key else []

    def free(self) -> list[dict]:
        """The keyboard went to another window, and what goes up from now on is not seen here."""
        busy = bool(self._down) or any(self._mods.values())
        self._mods, self._down = {}, {}
        self._alone.clear()
        return [{"do": "free"}] if busy else []

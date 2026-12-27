"""The mouse and the keyboard of this computer, moved by another device of the person.

A session of `taskfy/ui/screen_remote.py` uses this, after the person allowed that device, and so does
`taskfy/ui/agent_screen.py`, after the person turned it on for the agent. Everything here acts on the real computer, so the tests replace `send`.
"""

from __future__ import annotations

import ctypes
import math
import sys
from ctypes import c_int, c_long, c_ulong, c_ushort, c_void_p

from taskfy.core.errors import ValidationError
from taskfy.integrations.system.screen import Monitor

WINDOWS = sys.platform == "win32"
MOST_EVENTS = 200
MOST_TEXT = 5000
_MOVE, _ABSOLUTE, _WHOLE_DESKTOP, _WHEEL, _WHEEL_SIDE = 0x0001, 0x8000, 0x4000, 0x0800, 0x1000
# What presses, what releases and which of the extra buttons.
_BUTTONS = {
    "left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0), "middle": (0x0020, 0x0040, 0),
    "back": (0x0080, 0x0100, 1), "forward": (0x0080, 0x0100, 2),
}  # fmt: skip
MOST_HELD = 12
_EXTENDED, _UP, _UNICODE = 0x0001, 0x0002, 0x0004
_NOTCH = 120
MODIFIERS = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B}
KEYS = {
    "Enter": 0x0D, "Escape": 0x1B, "Backspace": 0x08, "Tab": 0x09, "Space": 0x20, "Delete": 0x2E, "Insert": 0x2D,
    "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
    "PrintScreen": 0x2C, "Menu": 0x5D, "CapsLock": 0x14, "Win": 0x5B, "Pause": 0x13, "ScrollLock": 0x91, "NumLock": 0x90,
    "Control": 0x11, "Alt": 0x12, "Shift": 0x10,
} | {f"F{number}": 0x6F + number for number in range(1, 13)}  # fmt: skip
# Without this mark Windows takes them for the keys of the number pad, and Shift changes them.
_FAR = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x5D, 0x5B, 0x90}


class _Mouse(ctypes.Structure):
    _fields_ = (("x", c_long), ("y", c_long), ("data", c_ulong), ("flags", c_ulong), ("time", c_ulong), ("extra", c_void_p))


class _Key(ctypes.Structure):
    _fields_ = (("code", c_ushort), ("scan", c_ushort), ("flags", c_ulong), ("time", c_ulong), ("extra", c_void_p))


class _Either(ctypes.Union):
    _fields_ = (("mouse", _Mouse), ("key", _Key))


class _Input(ctypes.Structure):
    _fields_ = (("kind", c_ulong), ("what", _Either))


def send(items: list[_Input]) -> int:
    """Give them to Windows together, so that nothing else gets in between. How many it took."""
    if not items or not WINDOWS:
        return 0
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = [ctypes.c_uint, c_void_p, c_int]
    return user32.SendInput(len(items), (_Input * len(items))(*items), ctypes.sizeof(_Input))


def _mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> _Input:
    return _Input(0, _Either(mouse=_Mouse(x, y, data & 0xFFFFFFFF, flags, 0, None)))


def _key(code: int, up: bool = False) -> _Input:
    flags = (_EXTENDED if code in _FAR else 0) | (_UP if up else 0)
    # The scan code too, because some programs only look at it.
    scan = ctypes.WinDLL("user32").MapVirtualKeyW(code, 0) if WINDOWS else 0
    return _Input(1, _Either(key=_Key(code, scan, flags, 0, None)))


def _letter(unit: int, up: bool) -> _Input:
    return _Input(1, _Either(key=_Key(0, unit, _UNICODE | (_UP if up else 0), 0, None)))


def _whole_desktop() -> tuple[int, int, int, int]:
    metric = ctypes.WinDLL("user32").GetSystemMetrics
    return metric(76), metric(77), metric(78), metric(79)


def _swapped() -> bool:
    """For who uses the mouse with the left hand, Windows changes the buttons after they arrive."""
    return WINDOWS and bool(ctypes.WinDLL("user32").GetSystemMetrics(23))


def place(monitor: Monitor, x: float, y: float, desktop: tuple[int, int, int, int]) -> tuple[int, int]:
    """From a part of one monitor, 0 to 1, to the units of the whole desktop, 0 to 65535."""
    left, top, width, height = desktop
    # The last pixel, and not the one after it, which is in the next monitor.
    column = monitor.x + min(monitor.width - 1, int(x * monitor.width))
    line = monitor.y + min(monitor.height - 1, int(y * monitor.height))
    return (
        math.ceil((column - left) * 65536 / max(1, width)),
        math.ceil((line - top) * 65536 / max(1, height)),
    )


def typed(text: str) -> list[_Input]:
    """Letters of any alphabet, without depending on the layout of this keyboard."""
    items = []
    for letter in text.replace("\r\n", "\n").replace("\r", "\n"):
        if letter in "\n\t":
            code = KEYS["Enter" if letter == "\n" else "Tab"]
            items += [_key(code), _key(code, True)]
        elif letter.isprintable():
            data = letter.encode("utf-16-le")
            units = [int.from_bytes(data[at : at + 2], "little") for at in range(0, len(data), 2)]
            items += [_letter(unit, False) for unit in units] + [_letter(unit, True) for unit in units]
    return items


def _code(name: str) -> int:
    if name in KEYS:
        return KEYS[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())
    if len(name) == 1 and WINDOWS:
        found = ctypes.WinDLL("user32").VkKeyScanW(ctypes.c_wchar(name))
        if found & 0xFFFF != 0xFFFF:
            return found & 0xFF
    raise ValidationError("Este computador não conhece esta tecla.")


class Hands:
    """What one device is doing. What it holds, of the mouse and of the keyboard, is released when it leaves."""

    def __init__(self):
        self.held: set[str] = set()
        self.keys: dict[int, None] = {}  # In the order they were pressed.

    def act(self, events: object, monitor: Monitor) -> bool:
        """Do them in order. False when Windows did not take them all."""
        if not isinstance(events, list) or len(events) > MOST_EVENTS:
            raise ValidationError("Pedido inválido.")
        desktop = _whole_desktop() if WINDOWS else (monitor.x, monitor.y, monitor.width, monitor.height)
        held, keys = set(self.held), dict(self.keys)
        items: list[_Input] = []
        for event in events:
            if not isinstance(event, dict):
                raise ValidationError("Pedido inválido.")
            items += self._read(event, monitor, desktop, held, keys)
        taken = send(items)
        # Even if only a part was taken, releasing a button that is up does no harm.
        whole = taken == len(items)
        self.held = held if whole else held | self.held
        self.keys = keys if whole else self.keys | keys
        return whole

    def _read(self, event: dict, monitor: Monitor, desktop, held: set[str], keys: dict[int, None]) -> list[_Input]:
        kind = event.get("do")
        if kind == "look":  # Only says that the device is still there.
            return []
        if kind == "text":
            return typed(str(event.get("text") or "")[:MOST_TEXT])
        if kind in ("press", "release"):
            code = _code(str(event.get("key") or ""))
            if kind == "release":
                # One that was never pressed may be the hand of who is at this computer.
                return [_key(code, True)] if keys.pop(code, "no") is None else []
            if code not in keys and len(keys) >= MOST_HELD:
                raise ValidationError("Pedido inválido.")
            keys[code] = None  # Pressed again while it is down, it repeats, as in any keyboard.
            return [_key(code)]
        if kind == "free":  # A request was lost, and one of the releases may have been in it.
            items = self._releases(held, keys)
            held.clear()
            keys.clear()
            return items
        wanted = event.get("with") or []
        if not isinstance(wanted, list):
            raise ValidationError("Pedido inválido.")
        extra = [MODIFIERS[name] for name in dict.fromkeys(wanted) if isinstance(name, str) and name in MODIFIERS]
        before, after = [_key(code) for code in extra], [_key(code, True) for code in reversed(extra)]
        if kind == "key":
            code = _code(str(event.get("key") or ""))
            return [*before, _key(code), _key(code, True), *after]
        if kind == "wheel":
            down, side = _amount(event.get("y", 0)), _amount(event.get("x", 0))
            turns = [_mouse(_WHEEL, data=-down)] if down else []
            turns += [_mouse(_WHEEL_SIDE, data=side)] if side else []
            return [*before, *turns, *after]
        if kind not in ("move", "click", "down", "up"):
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        x, y = place(monitor, _part(event.get("x")), _part(event.get("y")), desktop)
        items = [_mouse(_MOVE | _ABSOLUTE | _WHOLE_DESKTOP, x, y)]
        if kind == "move":
            return items
        button = str(event.get("button") or "left")
        if button not in _BUTTONS:
            raise ValidationError("Pedido inválido.")
        if button in ("left", "right") and _swapped():
            button = "right" if button == "left" else "left"
        down, up, which = _BUTTONS[button]
        press, release = _mouse(down, data=which), _mouse(up, data=which)
        if kind == "down":
            held.add(button)
            return [*items, press]
        if kind == "up":
            held.discard(button)
            return [*items, release]
        return [*items, *before, press, release, *after]

    def let_go(self) -> None:
        """The connection may have fallen in the middle of a drag."""
        items = self._releases(self.held, self.keys)
        self.held, self.keys = set(), {}
        send(items)

    @staticmethod
    def _releases(held: set[str], keys: dict[int, None]) -> list[_Input]:
        items = [_mouse(_BUTTONS[button][1], data=_BUTTONS[button][2]) for button in sorted(held)]
        return items + [_key(code, True) for code in reversed(keys)]


def _part(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValidationError("Pedido inválido.")
    return min(1.0, max(0.0, float(value)))


def _amount(value: object) -> int:
    """Notches of the wheel, that can be a fraction."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValidationError("Pedido inválido.")
    return round(min(20.0, max(-20.0, float(value))) * _NOTCH)

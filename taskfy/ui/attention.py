"""Whether somebody can be looking at the window, so that what moves on its own rests when nobody is."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from taskfy.ui.evolution_watch import seconds_away

AWAY_SECONDS = 120
LOOK_SECONDS = 1.0
_last: dict[int, tuple[float, bool]] = {}


def _covered(window: QWidget) -> bool:
    """Other programs are over all of it, like a game or a video in the whole screen."""
    if window.isActiveWindow():
        return False
    from taskfy.integrations.system.screen import own_processes, owner_at  # It opens numpy.

    place = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(window.winId())), ctypes.byref(place)):
        return False
    wide, tall, own = place.right - place.left, place.bottom - place.top, own_processes()
    parts = (0.08, 0.5, 0.92)
    return not any(owner_at(int(place.left + wide * x), int(place.top + tall * y)) in own for x in parts for y in parts)


def watched(widget: QWidget) -> bool:
    if QGuiApplication.platformName() != "windows":
        return True
    window, now = widget.window(), time.monotonic()
    key = int(window.winId())
    seen, answer = _last.get(key, (0.0, True))
    if now - seen >= LOOK_SECONDS:
        if len(_last) > 20:
            _last.clear()
        answer = seconds_away() < AWAY_SECONDS and not _covered(window)
        _last[key] = now, answer
    return answer

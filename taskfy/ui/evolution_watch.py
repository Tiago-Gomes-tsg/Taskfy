"""Keeps the self-improvement going while Taskfy is open, whatever page is on screen."""

from __future__ import annotations

import ctypes
import os
import sys

import psutil
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from taskfy.integrations.system import startup
from taskfy_evolution.launch import open_again

GIB = 1024**3
PROOF_MS = 60_000  # How long a new version has to stay open to be trusted.
AWAY_SECONDS = 10 * 60


def seconds_away() -> float:
    """How long ago the user last touched the keyboard or the mouse."""
    if not sys.platform.startswith("win"):
        return 0

    class LastInput(ctypes.Structure):
        _fields_ = (("size", ctypes.c_uint), ("time", ctypes.c_uint))

    info = LastInput(ctypes.sizeof(LastInput))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


def computer_ready() -> bool:
    """Automatic work waits for the charger and for free memory."""
    battery = psutil.sensors_battery()
    plugged = battery is None or battery.power_plugged is not False
    return plugged and psutil.virtual_memory().available > 1.5 * GIB


class EvolutionWatch(QObject):
    _told = Signal(str, str)
    changed = Signal()

    def __init__(self, services, window):
        super().__init__(window)
        self.services = services
        self.window = window
        self.engine = services.evolution
        self.engine.host.ready = computer_ready
        self.engine.wake()
        self._told.connect(self._news)
        self.engine.listen(self._tell)
        QTimer.singleShot(PROOF_MS, self, self.engine.confirm_start)
        QApplication.instance().aboutToQuit.connect(self._closing)

    def _tell(self, kind: str, text: str) -> None:
        try:
            self._told.emit(kind, text)
        except RuntimeError:  # Taskfy is closing and this object is gone.
            return

    def _news(self, kind: str, text: str) -> None:
        self.changed.emit()
        if kind == "waiting":
            self.window.notify("Uma melhoria espera a sua aprovação", text)
        elif kind == "installed":
            self.window.notify("Melhoria instalada", f"{text}. Vale quando o Taskfy abrir de novo.")
        elif kind and text:
            self.window.toast(text)

    def every_minute(self) -> None:
        if self.engine.state()["settings"]["free"] and self._may_restart():
            self.restart()
            return
        self.engine.tick()

    def _may_restart(self) -> bool:
        """In the free mode the new version enters by itself, but only when nobody is using the computer."""
        if not self.engine.restart_pending() or self.engine.work or seconds_away() < AWAY_SECONDS:
            return False
        agent = self.window.pages.open("agent")
        threads = self.services.agent_service.list_threads() if agent else []
        working = any(agent.local_runner.busy(thread.id) for thread in threads)
        focus = self.services.focus_service.active_session()
        return not (working or focus or self.window.audio_controller.is_playing() or self.window._modal_open())

    def restart(self) -> None:
        # Whoever left it in the tray does not want a window to appear.
        open_again(os.getpid(), *([] if self.window.isVisible() else [startup.FLAG]))
        self.window.quit_from_tray()

    def _closing(self) -> None:
        # Claude and the tests must not go on with nobody watching.
        self.engine.stop()
        self.engine.wait(5)

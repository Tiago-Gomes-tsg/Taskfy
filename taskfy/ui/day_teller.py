"""Tells the summary of the day aloud and keeps the forecast it needs."""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from taskfy.core.services.briefing_service import Line
from taskfy.core.time_utils import local_today
from taskfy.ui.agent_state import IDLE, SPEAKING
from taskfy.ui.components.widgets import last_line
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.voice import Speaker

ALOUD = "briefing.aloud"  # Whether it speaks by itself, once a day.
TOLD = "briefing.told"  # The last day it spoke by itself.
FRESH_SECONDS = 30 * 60
RETRY_SECONDS = 60
PATIENCE_MS = 6000  # It does not wait longer than this for the forecast before speaking.
NO_VOICE = (
    "Este computador não tem uma voz em português. Instale uma em Configurações do Windows, Hora e idioma, Fala."
)


class DayTeller(QObject):
    changed = Signal()  # The forecast arrived, or the voice started or stopped.

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.service = window.services.briefing_service
        self.settings = window.services.settings_service
        self.speaker = Speaker(self)
        self.speaker.changed.connect(self._speaking)
        self.speaking = False
        self._weather = None
        self._problem = ""
        self._seen: tuple[object, float] = (None, 0.0)  # Place and day, and until when the answer is good.
        self._looking = False
        self._due = False
        self._patience = QTimer(self, singleShot=True, interval=PATIENCE_MS)
        self._patience.timeout.connect(self._speak_first)

    def lines(self) -> list[Line]:
        return self.service.lines(self._weather, self._problem)

    def look(self) -> None:
        """Ask for the forecast again when the one it has is old."""
        place = (self.window.services.world_service.home(), local_today())
        if self._looking or (self._seen[0] == place and time.monotonic() < self._seen[1]):
            return
        if self._seen[0] != place:
            self._weather, self._problem = None, ""
        self._looking = True

        def done(weather: object) -> None:
            keep(weather, "", FRESH_SECONDS)

        def failed(error: str) -> None:
            keep(None, last_line(error, "A previsão não chegou."), RETRY_SECONDS)

        def keep(weather: object, problem: str, seconds: int) -> None:
            self._looking = False
            if place != (self.window.services.world_service.home(), local_today()):
                self.look()  # The city changed while the answer was on its way.
                return
            self._weather, self._problem = weather, problem
            self._seen = (place, time.monotonic() + seconds)
            self.changed.emit()
            if self._due:
                self._speak_first()

        run_in_background(self, self.service.weather, done, failed)

    # Voice

    def aloud(self) -> bool:
        return self.settings.get_bool(ALOUD, True)

    def set_aloud(self, on: bool) -> None:
        self.settings.set_bool(ALOUD, on)

    def busy(self) -> bool:
        """Speaking, or about to."""
        return self.speaking or self._due

    def silence(self) -> None:
        self._due = False
        if self.speaking:
            self.speaker.hush()

    def toggle(self) -> None:
        self._due = False
        if self.speaking:
            self.speaker.hush()
        elif not self.speaker.say(self.service.text(self.lines())):
            self.window.toast(NO_VOICE)

    def open_day(self) -> None:
        """The person opened Taskfy. The first time in a day, it tells the summary by itself."""
        self.look()
        if self._quiet():
            return
        self._due = True
        if self._looking:
            self._patience.start()
        else:
            self._speak_first()

    def _quiet(self) -> bool:
        return (
            not self.aloud()
            or self.settings.get(TOLD) == local_today().isoformat()
            or not self.window.isVisible()
            or self.window.isMinimized()
            or self.window.audio_controller.is_playing()
            or self.window.threat.active()
            or self.window.services.profile_service.get_profile().privacy_mode
        )

    def _speak_first(self) -> None:
        self._patience.stop()
        if not self._due or self._quiet():
            self._due = False
            return
        self._due = False
        self.settings.set(TOLD, local_today().isoformat())
        self.speaker.say(self.service.text(self.lines()))

    def _speaking(self, on: bool) -> None:
        if on == self.speaking:
            return
        self.speaking = on
        self.window.agent_state.show(SPEAKING if on else IDLE, source="briefing")
        self.changed.emit()

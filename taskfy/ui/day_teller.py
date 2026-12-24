"""Tells the summary of the day aloud and keeps the forecast, the appointments and the mail it needs."""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from taskfy.core.services.briefing_service import GoogleDay, Line
from taskfy.core.time_utils import local_today
from taskfy.ui.agent_state import IDLE, SPEAKING
from taskfy.ui.components.widgets import last_line
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.voice import NO_SOUND, Speaker

ALOUD = "briefing.aloud"  # Whether it speaks by itself, once a day.
TOLD = "briefing.told"  # The last day it spoke by itself.
FRESH_SECONDS = 30 * 60
GOOGLE_SECONDS = 10 * 60
RETRY_SECONDS = 60
PATIENCE_MS = 6000  # It does not wait longer than this for the internet before speaking.


class DayTeller(QObject):
    changed = Signal()  # News arrived, or the voice started or stopped.

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.service = window.services.briefing_service
        self.settings = window.services.settings_service
        self.speaker = Speaker(window.services.voice_service, self)
        self.speaker.level.connect(window.agent_state.level)
        self.speaker.changed.connect(self._speaking)
        self.speaking = False
        self._weather = None
        self._problem = ""
        self._seen: tuple[object, float] = (None, 0.0)  # Place and day, and until when the answer is good.
        self._looking = False
        self._google: GoogleDay | None = None
        self._google_seen: tuple[object, float] = (None, 0.0)  # Account and day, and until when the answer is good.
        self._asking = False
        self._due = False
        self._patience = QTimer(self, singleShot=True, interval=PATIENCE_MS)
        self._patience.timeout.connect(self._speak_first)

    def lines(self) -> list[Line]:
        return self.service.lines(self._weather, self._problem, google=self._google)

    def look(self) -> None:
        """Ask again for what is old."""
        self._look_weather()
        self._look_google()

    def _look_google(self) -> None:
        def current() -> tuple:
            return (self.settings.get("google.parts"), self.settings.get("google.changed"), local_today())

        account = current()
        if self._asking or (self._google_seen[0] == account and time.monotonic() < self._google_seen[1]):
            return
        if self._google_seen[0] != account:
            self._google = None
        if not account[0]:
            return
        self._asking = True

        def keep(found: GoogleDay | None) -> None:
            self._asking = False
            if account != current():
                self._look_google()  # The account or the calendar changed while the answer was on its way.
                return
            good = found and not found.agenda_problem and not found.mail_problem
            self._google = found
            self._google_seen = (account, time.monotonic() + (GOOGLE_SECONDS if good else RETRY_SECONDS))
            self._arrived()

        run_in_background(self, self.service.google_day, keep, lambda _error: keep(None))

    def _arrived(self) -> None:
        self.changed.emit()
        if self._due and not self._looking and not self._asking:
            self._speak_first()

    def _look_weather(self) -> None:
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
                self._look_weather()  # The city changed while the answer was on its way.
                return
            self._weather, self._problem = weather, problem
            self._seen = (place, time.monotonic() + seconds)
            self._arrived()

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
            self.window.toast(NO_SOUND)

    def open_day(self) -> None:
        """The person opened Taskfy. The first time in a day, it tells the summary by itself."""
        self.look()
        if self._quiet():
            return
        self._due = True
        if self._looking or self._asking:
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

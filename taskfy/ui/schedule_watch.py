from __future__ import annotations

import logging
from datetime import timedelta

from PySide6.QtCore import QObject, QTimer

from taskfy.core.time_utils import local_now

logger = logging.getLogger(__name__)


class ScheduleWatch(QObject):
    """Makes the tasks of study of the day and tells when each study begins, while Taskfy is open."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.schedule = window.services.schedule_service
        self.seen = local_now()
        QTimer.singleShot(0, self, self.follow)

    def follow(self) -> None:
        try:
            changed = self.schedule.refresh()
        except Exception:  # The window has to keep working without the schedule.
            logger.warning("O cronograma não pôde ser atualizado.", exc_info=True)
            return
        if changed and not self.window._modal_open():
            self.window._tasks_changed()

    def every_minute(self) -> None:
        self.follow()
        # After the computer slept, only what began a little while ago still matters.
        now = local_now()
        before, self.seen = max(self.seen, now - timedelta(minutes=10)), now
        if not self.window.services.settings_service.get_bool("runtime.background_notifications", True):
            return
        try:
            told = self.schedule.reminders(before, now)
        except Exception:
            logger.warning("O aviso do cronograma falhou.", exc_info=True)
            return
        for title, text in told:
            self.window.notify(title, text, "schedule")

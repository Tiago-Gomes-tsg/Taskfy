"""Cleaning, space, tidying, optimization and what happened to the room of the disks."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from threading import Event

from taskfy.core.services.settings_service import SettingsService
from taskfy.core.time_utils import local_today
from taskfy.integrations.system import probe
from taskfy.integrations.system.cleaner import Cleaner
from taskfy.integrations.system.places import Places, size_text
from taskfy.integrations.system.tidy import Tidier

HISTORY = "care.space"
WARN = "care.warn_gb"  # 0 turns the warning off.
WARNED = "care.warned"
WARN_USUAL = 15
WARN_MOST = 2000
DAYS_KEPT = 90
GIB = 1024**3


class CareService:
    def __init__(self, settings: SettingsService, data_dir: Path, places: Places | None = None):
        self.settings = settings
        self.places = places or Places.real(data_dir)
        self.cleaner = Cleaner(self.places)
        self.tidier = Tidier(self.places, data_dir / "organizar.json")
        self.stop = Event()  # When Taskfy closes. Each piece of work has its own as well.

    def volumes(self) -> list[dict]:
        return probe.volumes()

    # The room of the disks along the days

    def history(self) -> dict[str, list[tuple[str, int]]]:
        """Disk name to (day, free bytes), the oldest first."""
        try:
            found = json.loads(self.settings.get(HISTORY, "") or "{}")
            return {str(name): [(str(day), int(free)) for day, free in days] for name, days in found.items()}
        except (AttributeError, TypeError, ValueError):
            return {}

    def warn_limit(self) -> int:
        return max(0, min(WARN_MOST, self.settings.get_int(WARN, WARN_USUAL)))

    def set_warn_limit(self, gigabytes: int) -> None:
        # `get_int` reads "0" as a number, so 0 stays off.
        self.settings.set(WARN, str(max(0, min(WARN_MOST, gigabytes))))
        self.settings.set(WARNED, "")

    def watch(self) -> str:
        """Note the free room of today, and answer a warning when a disk is nearly full, once a day."""
        volumes, today = self.volumes(), local_today()
        history, first = self.history(), (today - timedelta(days=DAYS_KEPT)).isoformat()
        for item in volumes:
            days = [one for one in history.get(item["name"], []) if first <= one[0] < today.isoformat()]
            history[item["name"]] = [*days, (today.isoformat(), item["free"])]
        text = json.dumps(history, ensure_ascii=False)
        if text != self.settings.get(HISTORY):
            self.settings.set(HISTORY, text)
        limit = self.warn_limit() * GIB
        # A small partition is never as empty as the limit, so there it is a tenth of its size.
        full = [item for item in volumes if item["free"] < min(limit, item["total"] / 10 if limit else 0)]
        if not full or self.settings.get(WARNED) == today.isoformat():
            return ""
        self.settings.set(WARNED, today.isoformat())
        return "; ".join(f"{item['name']} tem só {size_text(item['free'])} livres" for item in full)

    def change(self, name: str, days: int = 7) -> int | None:
        """How much free room was won or, when negative, lost in the last days."""
        found = self.history().get(name, [])
        since = (local_today() - timedelta(days=days)).isoformat()
        recent = [free for day, free in found if day >= since]
        return recent[-1] - recent[0] if len(recent) > 1 else None

"""What a phone needs to know of the tasks here to warn at the right time with its app closed.

The phone keeps its own list and its own clock: this only tells what changed on this computer. Each task goes with the
version of the sync, so the newest one wins on the phone too (`Lembretes.java`). The rules of when to warn are the ones
of `notification_service.py`, and `celular/src/avisos.js` makes the same list from the data of the phone.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time as clock
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, time, timedelta

from taskfy.core.database.connection import connect
from taskfy.core.services.schedule_service import REMIND_AT, ScheduleService
from taskfy.core.time_utils import local_today, to_local
from taskfy.link.sync import SyncEngine

logger = logging.getLogger(__name__)

CLOSED_FOR = 30 * 24 * 60 * 60 * 1000  # How long a finished task is still told, for a phone that was away.
MOST = 500
# Only what the reminders depend on, to know at a low cost that nothing changed.
_LOOK = (
    "SELECT id, title, status, due_datetime, end_datetime, deleted_at, updated_at FROM tasks ORDER BY id",
    "SELECT id, task_id, day, start, minutes, done_at, skipped_at, gone FROM study_sessions ORDER BY id",
)


def _millis(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()[:24]


class Reminders:
    def __init__(self, sync: SyncEngine, schedule: ScheduleService, news: Callable[[], None] = lambda: None):
        self.sync, self.schedule, self.news = sync, schedule, news
        self._lock = threading.Lock()
        self._seen = ""
        self._items: list[dict] = []
        self._last: dict = {}

    def read(self) -> dict:
        """The tasks with a date, the ones closed lately with `at` 0, and the fire of tonight. Slow: not for the interface."""
        with self._lock:
            with closing(connect(self.sync.db_path)) as db:
                seen = _digest([[tuple(row) for row in db.execute(query)] for query in _LOOK])
            if seen != self._seen:
                # With only phones in the group, nobody else gives a version to what changed.
                if self.sync.apply([]):  # It also shows what an older version could not, and the window has to know.
                    self.news()
                self._items, self._seen = self._tasks(), seen
            day = datetime.combine(local_today(), time()).astimezone()
            content = {
                "items": self._items,
                "fires": self._fire(day),
                "day": [_millis(day), _millis(day + timedelta(days=1))],
            }
            mark = _digest(content)
            if mark != self._last.get("mark"):
                self._last = {"mark": mark, **content}
            return self._last

    def _tasks(self) -> list[dict]:
        with self.sync.store.scope() as db:
            rows = db.execute("SELECT * FROM records WHERE kind IN ('task', 'study_session')").fetchall()
        studies = {}
        for row in rows:
            if row["kind"] == "study_session" and not row["deleted"]:
                data = json.loads(row["data"])
                if data.get("task_id"):
                    studies[data["task_id"]] = data
        opened, closed = [], []
        oldest = clock.time() * 1000 - CLOSED_FOR
        for row in rows:
            if row["kind"] != "task":
                continue
            item = {"id": row["uid"], "version": row["version"]}
            task = json.loads(row["data"])
            live = not row["deleted"] and not task.get("deleted_at") and task.get("status") not in ("done", "archived")
            about = (_study(studies[row["uid"]]) if row["uid"] in studies else _deadline(task)) if live else None
            if about:
                opened.append(item | about | {"title": task["title"]})
            elif int(row["version"][:13]) > oldest:
                closed.append(item | {"kind": "task", "at": 0})
        now = clock.time() * 1000
        opened.sort(key=lambda one: abs(one["at"] - now))
        closed.sort(key=lambda one: one["version"], reverse=True)
        return opened[:MOST] + closed[: MOST - 100]

    def _fire(self, day: datetime) -> list[dict]:
        try:
            told = self.schedule.fire_reminder(day.date())
        except Exception:  # The deadlines go even when the schedule cannot be read.
            logger.warning("O foguinho não pôde ser lido para o celular.", exc_info=True)
            return []
        if not told:
            return []
        return [{"at": _millis(datetime.combine(day.date(), time(REMIND_AT)).astimezone()), "title": told[0], "text": told[1]}]


def _deadline(task: dict) -> dict | None:
    due = to_local(task.get("due_datetime") or task.get("end_datetime"))
    return {"kind": "task", "at": _millis(due)} if due else None


def _study(session: dict) -> dict | None:
    if session.get("done_at") or session.get("skipped_at") or session.get("gone"):
        return None
    begin = to_local(f"{session['day']}T00:00")
    if not begin:
        return None
    begin = datetime.combine(begin.date(), time()) + timedelta(minutes=session["start"])
    return {"kind": "study", "at": _millis(begin.astimezone()), "minutes": session["minutes"]}

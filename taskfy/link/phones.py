"""What this computer says to the phones, which only make requests and never answer one.

The phone asks "anything for me?" and the answer waits until there is something to tell. Nothing here is written
to the disk. The notifications of the phone are not read: they stay there by choice, and what an older
version of the phone app sends about them is ignored.
"""

from __future__ import annotations

import math
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

HOLD_SECONDS = 50  # Below what the network equipment waits before it forgets a silent connection.
KEEP = {"ring": 120, "quiet": 120, "clip": 600}
MAX_IMAGES = 3
MOST_RESULTS = 10
SWITCHES = ("clip", "ring")


@dataclass
class _Line:
    """The conversation with one phone."""

    events: list[dict] = field(default_factory=list)
    count: int = 0
    turn: int = 0
    waiting: bool = False
    owed: int = 0  # How many results of what was asked did not come yet.
    allows: dict[str, bool] = field(default_factory=dict)


class Phones:
    """`tell` receives (subject, value) from other threads: "result" or "line"."""

    def __init__(
        self, wants: Callable[[], dict[str, bool]], tell: Callable[[str, object], object], running: Callable[[], bool] = lambda: True
    ):
        self.wants, self._tell, self._running = wants, tell, running
        self.id = secrets.token_hex(8)  # A phone that knows another id is talking to a program that closed.
        self._lines: dict[str, _Line] = {}
        self._images: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._tasks: dict = {}  # The deadlines here, from `Reminders`.
        self._asked_tasks = -math.inf
        self._change = threading.Condition()

    # The phone asks

    def answer(self, phone: str, data: dict, hold: float = HOLD_SECONDS) -> dict:
        wants = self.wants()
        mark = data.get("tasks")  # The last list this phone got. Without it, its warnings are off or it is an older app.
        if isinstance(mark, str):
            self._asked_tasks = time.monotonic()
        with self._change:
            line = self._lines.setdefault(phone, _Line())
            line.turn += 1
            turn = line.turn
            self._change.notify_all()  # An older question of this phone, from a lost connection, ends now.
            known = data.get("line") == self.id
            allows = data.get("allows") if isinstance(data.get("allows"), dict) else {}
            line.allows = {name: allows.get(name) is True for name in SWITCHES}
            if known:
                done = data.get("done") if isinstance(data.get("done"), int) else 0
                # The result can come some questions later, so only the ones that came are taken away.
                results = data["results"][: line.owed] if isinstance(data.get("results"), list) else []
                line.owed -= len(results)
                line.events = [event for event in line.events if event["n"] > done]
            else:
                results = []
        self._tell("line", phone)
        # A result is a message on this screen, so only of what this computer asked, and one for each.
        for result in results:
            if isinstance(result, dict):
                self._tell("result", {"phone": phone, "ok": result.get("ok") is True, "text": str(result.get("text") or "")[:200]})
        if not known:
            return {"line": self.id, "wants": wants, "events": []}
        asked = data.get("wants")
        # With news to deliver, the phone asks for an answer at once: only then it knows that they arrived.
        wait = data.get("wait")
        until = time.monotonic() + (min(hold, max(wait, 0)) if isinstance(wait, int | float) else hold)
        with self._change:
            line.waiting = True
            while line.turn == turn and self._running():
                self._expire(line)
                left = until - time.monotonic()
                if line.events or self.wants() != asked or self._news_of_tasks(mark) or left <= 0:
                    break
                self._change.wait(min(left, 5))
            if line.turn == turn:
                line.waiting = False
            events = [{name: value for name, value in event.items() if name != "until"} for event in line.events]
            tasks = {"tasks": self._tasks} if line.turn == turn and self._news_of_tasks(mark) else {}
            return {"line": self.id, "wants": self.wants(), "events": events if line.turn == turn else []} | tasks

    def _news_of_tasks(self, mark: object) -> bool:
        return isinstance(mark, str) and bool(self._tasks) and self._tasks["mark"] != mark

    def wants_tasks(self) -> bool:
        """Some phone near warns of deadlines, so it is worth reading them."""
        return time.monotonic() - self._asked_tasks < 3 * HOLD_SECONDS

    def set_tasks(self, tasks: dict) -> None:
        with self._change:
            self._tasks = tasks
            self._change.notify_all()

    @staticmethod
    def _expire(line: _Line) -> None:
        now = time.monotonic()
        line.events = [event for event in line.events if event["until"] > now]

    # This computer speaks

    def push(self, phone: str, kind: str, **values: object) -> None:
        with self._change:
            line = self._lines.setdefault(phone, _Line())
            self._expire(line)
            if kind == "clip":  # Only the last copied thing matters.
                line.events = [event for event in line.events if event["kind"] != "clip"]
            elif kind in ("ring", "quiet"):
                line.events = [event for event in line.events if event["kind"] not in ("ring", "quiet")]
            line.count += 1
            line.owed = min(line.owed + 1, MOST_RESULTS)
            line.events.append({"n": line.count, "kind": kind, "until": time.monotonic() + KEEP[kind], **values})
            self._change.notify_all()

    def drop_copied(self) -> None:
        """The person turned the copies off, so what still waits does not go."""
        with self._change:
            self._images.clear()
            for line in self._lines.values():
                line.events = [event for event in line.events if event["kind"] != "clip"]

    def add_image(self, data: bytes, kind: str) -> str:
        name = secrets.token_hex(16)
        with self._change:
            self._images[name] = (data, kind)
            while len(self._images) > MAX_IMAGES:
                self._images.popitem(last=False)
        return name

    def image(self, name: str) -> tuple[bytes, str] | None:
        with self._change:
            return self._images.get(name)

    # What the pages show

    def allows(self, phone: str, name: str) -> bool:
        with self._change:
            return bool((line := self._lines.get(phone)) and line.allows.get(name))

    def met(self, phone: str) -> bool:
        """The phone has the version that knows this conversation and called since the program opened."""
        return phone in self._lines

    def review(self) -> None:
        """The switches changed: whoever waits gets the new ones."""
        with self._change:
            self._change.notify_all()

    def forget(self, phones: set[str]) -> None:
        """Drop the ones that are no longer in the group."""
        with self._change:
            for phone in set(self._lines) - phones:
                self._lines.pop(phone).turn += 1
            self._change.notify_all()

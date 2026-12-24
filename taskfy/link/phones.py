"""What this computer says to the phones, which only make requests and never answer one.

The phone asks "anything for me?" and the answer waits until there is something to tell. Nothing here is written
to the disk: the notices of the phone live in the memory of this computer while the program is open.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from taskfy.core.errors import ValidationError

HOLD_SECONDS = 50  # Below what the network equipment waits before it forgets a silent connection.
KEEP = {"ring": 120, "quiet": 120, "reply": 120, "dismiss": 600, "clip": 600}
MAX_NOTICES = 200
MAX_IMAGES = 3
SWITCHES = ("notices", "clip", "ring")


def _moment(value: object) -> str:
    seconds = value / 1000 if isinstance(value, int | float) and 0 < value < 1e14 else time.time()
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Notice:
    key: str
    phone: str
    app: str
    name: str
    title: str
    text: str
    when: str
    can_reply: bool = False
    hidden: bool = False


@dataclass
class _Line:
    """The conversation with one phone."""

    events: list[dict] = field(default_factory=list)
    count: int = 0
    turn: int = 0
    waiting: bool = False
    allows: dict[str, bool] = field(default_factory=dict)
    notices: OrderedDict[str, Notice] = field(default_factory=OrderedDict)


class Phones:
    """`tell` receives (subject, value) from other threads: "notices", "new", "result" or "line"."""

    def __init__(
        self, wants: Callable[[], dict[str, bool]], tell: Callable[[str, object], object], running: Callable[[], bool] = lambda: True
    ):
        self.wants, self._tell, self._running = wants, tell, running
        self.id = secrets.token_hex(8)  # A phone that knows another id is talking to a program that closed.
        self._lines: dict[str, _Line] = {}
        self._images: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._change = threading.Condition()

    # The phone asks

    def answer(self, phone: str, data: dict, hold: float = HOLD_SECONDS) -> dict:
        wants = self.wants()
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
                line.events = [event for event in line.events if event["n"] > done]
        fresh = self._take(phone, line, data.get("notices"), wants["notices"]) if known else []
        self._tell("line", phone)
        if fresh:
            self._tell("new", fresh)
        for result in data.get("results") or [] if isinstance(data.get("results"), list) else []:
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
                if line.events or self.wants() != asked or left <= 0:
                    break
                self._change.wait(min(left, 5))
            if line.turn == turn:
                line.waiting = False
            events = [{name: value for name, value in event.items() if name != "until"} for event in line.events]
            return {"line": self.id, "wants": self.wants(), "events": events if line.turn == turn else []}

    @staticmethod
    def _expire(line: _Line) -> None:
        now = time.monotonic()
        line.events = [event for event in line.events if event["until"] > now]

    def _take(self, phone: str, line: _Line, news: object, wanted: bool) -> list[Notice]:
        """Keep what changed in the notices and answer the ones that just arrived."""
        if not isinstance(news, dict):
            return []
        items = news.get("items") if isinstance(news.get("items"), list) else []
        gone = news.get("gone") if isinstance(news.get("gone"), list) else []
        whole = news.get("all") is True
        fresh = []
        with self._change:
            if whole:
                line.notices.clear()
            for key in gone:
                line.notices.pop(str(key), None)
            for item in items if wanted else []:
                if not isinstance(item, dict) or not (notice := self._read(phone, item)):
                    continue
                before = line.notices.pop(notice.key, None)
                line.notices[notice.key] = notice
                if not whole and (not before or (before.title, before.text) != (notice.title, notice.text)):
                    fresh.append(notice)
            while len(line.notices) > MAX_NOTICES:
                line.notices.popitem(last=False)
        self._tell("notices", phone)
        return fresh

    @staticmethod
    def _read(phone: str, item: dict) -> Notice | None:
        key, when = str(item.get("key") or "")[:300], item.get("when")
        if not key:
            return None
        hidden = item.get("hidden") is True
        return Notice(
            key, phone, str(item.get("app") or "")[:200], str(item.get("name") or "")[:80],
            str(item.get("title") or "")[:200], "" if hidden else str(item.get("text") or "")[:4000],
            _moment(when), item.get("reply") is True, hidden,
        )  # fmt: skip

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
            line.events.append({"n": line.count, "kind": kind, "until": time.monotonic() + KEEP[kind], **values})
            self._change.notify_all()

    def reply(self, phone: str, key: str, text: str) -> None:
        text = text.strip()
        if not text:
            raise ValidationError("Escreva a resposta.")
        self.push(phone, "reply", key=key, text=text[:4000])

    def dismiss(self, phone: str, key: str) -> None:
        with self._change:
            if line := self._lines.get(phone):
                line.notices.pop(key, None)
        self.push(phone, "dismiss", key=key)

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

    def notices(self) -> list[Notice]:
        with self._change:
            found = [notice for line in self._lines.values() for notice in line.notices.values()]
        return sorted(found, key=lambda notice: notice.when, reverse=True)

    def allows(self, phone: str, name: str) -> bool:
        with self._change:
            return bool((line := self._lines.get(phone)) and line.allows.get(name))

    def met(self, phone: str) -> bool:
        """The phone has the version that knows this conversation and called since the program opened."""
        return phone in self._lines

    def review(self) -> None:
        """The switches changed: whoever waits gets the new ones."""
        if not self.wants()["notices"]:
            with self._change:
                for line in self._lines.values():
                    line.notices.clear()
        with self._change:
            self._change.notify_all()

    def forget(self, phones: set[str]) -> None:
        """Drop the ones that are no longer in the group."""
        with self._change:
            for phone in set(self._lines) - phones:
                self._lines.pop(phone).turn += 1
            self._change.notify_all()

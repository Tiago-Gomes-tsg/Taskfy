"""Watches and uses the screen of another computer. Three threads talk to it: images, touches and sound."""

from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import suppress

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtGui import QImage, QPainter

from taskfy.integrations.system.screen import unpack
from taskfy.link.errors import LinkError
from taskfy.link.line import Line

logger = logging.getLogger(__name__)
TOUCH_SECONDS = 0.016  # Movements of the mouse in the meantime become one.
PATH = "/controle/ao-vivo"


def put_together(before: QImage | None, header: dict, body: bytes) -> QImage | None:
    """The image with the new pieces over it. None when a piece is missing."""
    width, height, parts = header["width"], header["height"], header["parts"]
    if not 0 < width <= 8192 or not 0 < height <= 8192:
        return None
    if before is None or before.width() != width or before.height() != height:
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(0)
    else:
        image = before.copy()
    painter = QPainter(image)
    try:
        start = 0
        for x, y, _wide, _high, size in parts:
            piece = QImage.fromData(body[start : start + size], "JPG")
            start += size
            if piece.isNull():
                return None
            painter.drawImage(QPoint(x, y), piece)
    finally:
        painter.end()
    return image


def join_events(events: list[dict]) -> list[dict]:
    """A movement followed by another says nothing. Turns of the wheel in a row add up."""
    joined: list[dict] = []
    for event in events:
        last = joined[-1] if joined else None
        if last and event["do"] == last["do"] == "move":
            joined[-1] = event
        elif last and event["do"] == last["do"] == "wheel" and event.get("with") == last.get("with"):
            joined[-1] = event | {side: last.get(side, 0) + event.get(side, 0) for side in ("x", "y")}
        else:
            joined.append(event)
    return joined


class ScreenWatch(QObject):
    opened = Signal(dict)  # `control`, `screens`.
    image = Signal(QImage, dict)
    sound = Signal(bytes)
    told = Signal(str)  # Something that did not work, while the rest goes on.
    ended = Signal(str)  # Why. Empty when it was asked here.
    copied = Signal(str)

    def __init__(self, link, device_id: str, parent=None):
        super().__init__(parent)
        self._link, self._device_id = link, device_id
        self._key = ""
        self._stopped = threading.Event()
        self._waiting: list[dict] = []
        self._news = threading.Condition()
        self._hear = threading.Event()
        self.screen, self.kind = 0, "even"
        threading.Thread(target=self._watch, name="taskfy-ver", daemon=True).start()

    # From the interface

    def touch(self, *events: dict) -> None:
        with self._news:
            self._waiting += [event | {"screen": self.screen} for event in events]
            self._news.notify()

    def paste(self, text: str) -> None:
        self.touch({"do": "clipboard", "text": text})

    def fetch(self) -> None:
        self.touch({"do": "clipboard", "text": None})

    def hear(self, on: bool) -> None:
        self._hear.set() if on else self._hear.clear()

    def stop(self) -> None:
        self._stopped.set()
        self._hear.set()
        with self._news:
            self._news.notify_all()

    # In the threads

    def _emit(self, signal, *values) -> None:
        with suppress(RuntimeError):  # The window was closed in the meantime.
            signal.emit(*values)

    def _finish(self, reason: str) -> None:
        if not self._stopped.is_set():
            self.stop()
            self._emit(self.ended, reason)

    def _watch(self) -> None:
        line = Line(self._link, self._device_id)
        try:
            answer = json.loads(line.ask("POST", f"{PATH}/abrir", {}))
            self._key = str(answer["session"])
            if not self._stopped.is_set():
                self._emit(self.opened, answer)
                for work in (self._send, self._listen):
                    threading.Thread(target=work, daemon=True).start()
            self._look(line)
        except LinkError as exc:
            old = exc.status == 404
            self._finish("O Taskfy do outro computador é antigo e não mostra a tela ao vivo. Atualize-o." if old else str(exc))
        except Exception:
            logger.exception("Falha ao ver a tela do outro computador")
            self._finish("Não consegui mostrar a tela do outro computador.")
        finally:
            if self._key:
                with suppress(LinkError):
                    line.ask("POST", f"{PATH}/fechar", {"session": self._key})
            line.close()

    def _look(self, line: Line) -> None:
        seen, image, shape, missed = 0, None, None, 0
        while not self._stopped.is_set():
            wanted = (self.screen, self.kind)
            query = f"session={self._key}&screen={wanted[0]}&kind={wanted[1]}&seen={seen}"
            try:
                header, body = unpack(line.ask("GET", f"{PATH}/quadro?{query}"))
            except LinkError as exc:
                missed += 1
                # A short failure of the Wi-Fi. A refusal has a status that says so.
                if exc.status in (401, 403, 404, 409, 410) or missed > 3:
                    raise
                seen = 0
                self._stopped.wait(0.5)
                continue
            missed, seen = 0, header["number"]
            if header["width"]:
                now = (header["screen"], header["width"], header["height"])
                fresh = put_together(image if now == shape else None, header, body)
                if fresh is None:
                    seen = 0
                    continue
                image, shape = fresh, now
            self._emit(self.image, image if image is not None else QImage(), header)

    def _send(self) -> None:
        line = Line(self._link, self._device_id)
        while not self._stopped.is_set():
            with self._news:
                self._news.wait_for(lambda: self._waiting or self._stopped.is_set())
                events, self._waiting = self._waiting, []
            if self._stopped.is_set():
                break
            try:
                self._deliver(line, join_events(events))
            except LinkError as exc:
                self._emit(self.told, str(exc))
            time.sleep(TOUCH_SECONDS)
        line.close()

    def _deliver(self, line: Line, events: list[dict]) -> None:
        group: list[dict] = []

        def give() -> None:
            if group:
                data = {"session": self._key, "screen": group[0]["screen"], "events": list(group)}
                group.clear()
                line.ask("POST", f"{PATH}/mao", data)

        for event in events:
            if event["do"] == "clipboard":
                give()
                data = {"session": self._key} | ({} if event["text"] is None else {"text": event["text"]})
                answer = json.loads(line.ask("POST", f"{PATH}/copiar", data))
                self._emit(self.copied, str(answer.get("text") or "") if event["text"] is None else "\0")
                continue
            if group and (group[0]["screen"] != event["screen"] or len(group) >= 100):
                give()
            group.append(event)
        give()

    def _listen(self) -> None:
        line = Line(self._link, self._device_id)
        seen, told = 0, False
        while not self._stopped.is_set():
            if not self._hear.is_set():
                self._hear.wait()
                seen = 0
                continue
            try:
                header, data = unpack(line.ask("GET", f"{PATH}/som?session={self._key}&seen={seen}"))
            except LinkError:
                self._stopped.wait(1)
                continue
            if header["failed"] and not told:
                told = True
                self._emit(self.told, "O outro computador não tem uma saída de som para ouvir.")
            seen = header["last"]
            if data and self._hear.is_set() and not self._stopped.is_set():
                self._emit(self.sound, data)
        line.close()

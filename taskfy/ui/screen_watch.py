"""Watches and uses the screen of another computer. Three threads talk to it: images, touches and sound.
When the connection falls, it comes back by itself."""

from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtGui import QImage, QPainter

from taskfy.integrations.system.screen import unpack
from taskfy.link.errors import LinkError
from taskfy.link.line import Line
from taskfy.link.signing import SigningKey
from taskfy.ui.image_utils import read_image

logger = logging.getLogger(__name__)
TOUCH_SECONDS = 0.016  # Movements of the mouse in the meantime become one.
PATH = "/controle/ao-vivo"
OVER = (401, 403, 404, 409)  # Trying again would not help.
MOST_SCREENS = 16
RETURN_SECONDS = 120  # How long it tries to come back by itself.
LOOK_SECONDS = 5  # The full access forgets, after a while, a device that says nothing.
OLD = "O Taskfy do outro computador é antigo e não mostra a tela ao vivo. Atualize-o."


def _check_header(header: dict) -> None:
    """The other computer writes it, and the page draws what it says."""
    screens = header.get("screens")
    if (
        not isinstance(screens, list)
        or len(screens) > MOST_SCREENS
        or not isinstance(header.get("screen"), int)
        or not 0 <= header["screen"] < max(1, len(screens))
        or not isinstance(header.get("note"), str)
    ):
        raise LinkError("O outro computador respondeu algo que este Taskfy não entende.", 409)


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
            piece = read_image(body[start : start + size], ("jpeg",))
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


class Pace:
    """Chooses the size of the image by how long the network takes with it."""

    ORDER = ("fast", "even", "sharp")

    def __init__(self):
        self._at = 1
        self._good = self._bad = 0
        self._until, self._rest = 0.0, 30.0

    @property
    def kind(self) -> str:
        return self.ORDER[self._at]

    def saw(self, seconds: float, size: int, now: float) -> None:
        """How long `size` bytes took. A small piece says nothing about the network."""
        if size < 20_000:
            return
        self._bad = self._bad + 1 if seconds > 0.15 else 0
        # A whole image that came at once is worth many pieces.
        self._good = self._good + (6 if size > 60_000 else 1) if seconds < 0.05 else 0
        if self._bad >= 3 and self._at > 0:
            self._at -= 1
            self._until, self._rest = now + self._rest, min(240.0, self._rest * 2)
            self._good = self._bad = 0
        elif self._good >= 6 and self._at < len(self.ORDER) - 1 and now >= self._until:
            self._at += 1
            self._good = self._bad = 0


class ScreenWatch(QObject):
    asking = Signal()  # Someone at the other computer has to accept.
    opened = Signal(dict)  # `control`, `screens`. Again after each time it comes back.
    lost = Signal()  # The connection fell, and it is trying again by itself.
    image = Signal(QImage, dict)
    sound = Signal(bytes)
    told = Signal(str)  # Something that did not work, while the rest goes on.
    ended = Signal(str, int)  # Why, and the status of the refusal.
    copied = Signal(object)  # What is copied there: `text`, `image` or `files`, and `auto` when nobody asked.
    placed = Signal(str)  # It is ready to be pasted there.
    moving = Signal(str)  # How a file is going. Empty at the end.
    fetched = Signal(list)  # The files that came.

    def __init__(self, link, device_id: str, parent=None):
        super().__init__(parent)
        self._link, self._device_id = link, device_id
        self._key = ""
        self._can: list[str] = []
        self._on = False  # Whether there is a session now.
        self._stopped = threading.Event()
        self._waiting: list[dict] = []
        self._news = threading.Condition()
        self._hear = threading.Event()
        self.screen, self.kind = 0, "even"
        self.shares = True  # What is copied there comes by itself.
        self._pace = Pace()
        self._own: SigningKey | None = None  # Made in the thread, because it reads the secrets.
        self._full = ""  # What to sign with each touch. Empty when this computer has no full access there.
        self._looked = 0.0
        threading.Thread(target=self._watch, name="taskfy-ver", daemon=True).start()

    @property
    def point(self) -> str:
        """The public key of this computer for the other one."""
        return self._own.point if self._own else ""

    # From the interface

    def touch(self, *events: dict) -> None:
        with self._news:
            if self._on:  # A click over an old image must not arrive later.
                self._waiting += [event | {"screen": self.screen} for event in events]
                self._news.notify()

    def paste(self, content: dict, *, auto: bool = False) -> None:
        """`content` has `text` or `image`. It keeps its place among the keys, so Ctrl+V finds it there."""
        self.touch({"do": "clipboard", "give": content, "auto": auto})

    def fetch(self) -> None:
        self.touch({"do": "clipboard", "give": None, "auto": False})

    def hear(self, on: bool) -> None:
        self._hear.set() if on else self._hear.clear()

    def stop(self) -> None:
        self._stopped.set()
        self._hear.set()
        with self._news:
            self._on = False
            self._news.notify_all()

    def send_files(self, paths: list[Path]) -> None:
        threading.Thread(target=self._send_files, args=(list(paths),), daemon=True).start()

    def fetch_files(self, files: list[dict]) -> None:
        threading.Thread(target=self._fetch_files, args=(list(files),), daemon=True).start()

    # In the threads

    def _emit(self, signal, *values) -> None:
        with suppress(RuntimeError):  # The window was closed in the meantime.
            signal.emit(*values)

    def _finish(self, reason: str, status: int = 0) -> None:
        if not self._stopped.is_set():
            self.stop()
            self._emit(self.ended, reason, status)

    def _watch(self) -> None:
        line = Line(self._link, self._device_id)
        fallen = 0.0
        try:
            while not self._stopped.is_set():
                try:
                    self._enter(line, first=not self._key)
                    fallen = 0.0
                    self._look(line)
                except LinkError as exc:
                    now = time.monotonic()
                    fallen = fallen or now
                    # The session that ended there by silence can be opened again. A refusal says so when it is.
                    if not self._key or exc.status in OVER or now - fallen > RETURN_SECONDS:
                        raise
                    with self._news:
                        self._on, self._waiting = False, []
                    line.close()
                    self._emit(self.lost)
                    self._stopped.wait(min(4.0, 0.5 + (now - fallen) / 4))
        except LinkError as exc:
            old = exc.status == 404
            self._finish(OLD if old else str(exc), exc.status)
        except Exception:
            logger.exception("Falha ao ver a tela do outro computador")
            self._finish("Não consegui mostrar a tela do outro computador.")
        finally:
            if self._key:
                with suppress(LinkError):
                    line.ask("POST", f"{PATH}/fechar", {"session": self._key})
            line.close()

    def _enter(self, line: Line, *, first: bool) -> None:
        if not self._own:
            self._own = SigningKey(self._link.settings, self._device_id)
        who = {"key": self.point}
        try:
            answer = json.loads(line.ask("POST", f"{PATH}/abrir", who))
        except LinkError as exc:
            if exc.status != 403 or not first:
                raise
            self._ask(line, exc)
            if self._stopped.is_set():
                return
            answer = json.loads(line.ask("POST", f"{PATH}/abrir", who))
        new = not self._key
        self._key, self._can = str(answer["session"]), list(answer.get("can") or [])
        if self._stopped.is_set():
            return
        with self._news:
            self._on = True
        self._emit(self.opened, answer)
        if new:
            for work in (self._send, self._listen):
                threading.Thread(target=work, daemon=True).start()

    def _ask(self, line: Line, refused: LinkError) -> None:
        """Wait for the click of who is there. Giving up here closes the question there."""
        told = False
        while not self._stopped.is_set():
            try:
                state = json.loads(line.ask("POST", f"{PATH}/pedir", {})).get("state")
            except LinkError as exc:
                if exc.status == 404:  # An older Taskfy, where nobody could ask.
                    raise refused from exc
                raise
            if state == "allowed":
                return
            if not told:
                told = True
                self._emit(self.asking)

    def _look(self, line: Line) -> None:
        seen, image, shape, missed, copied = 0, None, None, 0, 0
        while not self._stopped.is_set():
            wanted = (self.screen, self._pace.kind if self.kind == "auto" else self.kind)
            query = f"session={self._key}&screen={wanted[0]}&kind={wanted[1]}&seen={seen}"
            began = time.monotonic()
            try:
                header, body = unpack(line.ask("GET", f"{PATH}/quadro?{query}"))
            except LinkError as exc:
                missed += 1
                # A short failure of the Wi-Fi. A refusal has a status that says so.
                if exc.status in (*OVER, 410) or missed > 1:
                    raise
                seen = 0
                self._stopped.wait(0.3)
                continue
            _check_header(header)
            now = time.monotonic()
            if "spent" in header:
                self._pace.saw(now - began - header["spent"] / 1000, len(body), now)
            missed, seen = 0, header["number"]
            self._full = str(header.get("full") or "")
            if self._full and now - self._looked > LOOK_SECONDS:
                self._looked = now
                self.touch({"do": "look"})
            if header["width"]:
                now_shape = (header["screen"], header["width"], header["height"])
                fresh = put_together(image if now_shape == shape else None, header, body)
                if fresh is None:
                    seen = 0
                    continue
                image, shape = fresh, now_shape
            if header.get("copied", 0) != copied:
                copied = header["copied"]
                if self.shares:
                    self.touch({"do": "clipboard", "give": None, "auto": True})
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
                if "hold" in self._can:
                    self.touch({"do": "free"})  # What went up in the lost request would stay down there.
                if exc.status not in (410, 503):  # The images already told that the connection fell.
                    self._emit(self.told, str(exc))
            except Exception:
                logger.exception("Falha ao usar o outro computador")
            time.sleep(TOUCH_SECONDS)
        line.close()

    def _deliver(self, line: Line, events: list[dict]) -> None:
        group: list[dict] = []

        def give() -> None:
            if group:
                data = {"screen": group[0]["screen"], "events": list(group)}
                group.clear()
                if self._full and self._own:
                    data = {"signed": self._own.sign(self._full, json.dumps(data, ensure_ascii=False))}
                data["session"] = self._key
                line.ask("POST", f"{PATH}/mao", data)

        for event in events:
            if event["do"] == "clipboard":
                give()
                self._share(line, event["give"], event["auto"])
                continue
            if group and (group[0]["screen"] != event["screen"] or len(group) >= 100):
                give()
            group.append(event)
        give()

    def _share(self, line: Line, content: dict | None, auto: bool) -> None:
        try:
            answer = json.loads(line.ask("POST", f"{PATH}/copiar", {"session": self._key} | (content or {})))
        except LinkError as exc:
            if not auto:
                raise
            logger.info("Sem copiar entre os computadores: %s", exc)
            return
        if content is None:
            self._emit(self.copied, answer | {"auto": auto})
        elif not auto:
            self._emit(self.placed, "files" if "files" in content else "image" if "image" in content else "text")

    # The files

    def _send_files(self, paths: list[Path]) -> None:
        hashes = []
        try:
            for number, path in enumerate(paths, 1):
                many = f" ({number} de {len(paths)})" if len(paths) > 1 else ""
                self._emit(self.moving, f"Preparando {path.name}{many}")
                hashes.append(self._link.send_file(
                    self._device_id, path, self._teller(f"Enviando {path.name}{many}"), self._stopped.is_set
                ))  # fmt: skip
            self.touch({"do": "clipboard", "give": {"files": hashes}, "auto": False})
        except (LinkError, OSError) as exc:
            self._emit(self.told, str(exc) if isinstance(exc, LinkError) else "Não consegui ler um dos arquivos.")
        finally:
            self._emit(self.moving, "")

    def _fetch_files(self, files: list[dict]) -> None:
        came = []
        try:
            for index, file in enumerate(files):
                name = str(file["name"])
                many = f" ({index + 1} de {len(files)})" if len(files) > 1 else ""
                place = f"{PATH}/arquivo?session={self._key}&index={index}&name={quote(name, safe='')}"
                came.append(self._link.fetch_file(
                    self._device_id, place, name, int(file["size"]), self._teller(f"Trazendo {name}{many}"), self._stopped.is_set
                ))  # fmt: skip
        except (LinkError, OSError) as exc:
            self._emit(self.told, str(exc) if isinstance(exc, LinkError) else "Não consegui guardar um dos arquivos.")
        finally:
            self._emit(self.moving, "")
        if came:
            self._emit(self.fetched, came)

    def _teller(self, text: str):
        last = [-1]

        def tell(done: int, size: int) -> None:
            part = done * 100 // size if size else 100
            if part != last[0]:
                last[0] = part
                self._emit(self.moving, f"{text}: {part}%")

        return tell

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
                seen = 0
                self._stopped.wait(1)
                continue
            if header["failed"] and not told:
                told = True
                self._emit(self.told, "O outro computador não tem uma saída de som para ouvir.")
            seen = header["last"]
            if data and self._hear.is_set() and not self._stopped.is_set():
                self._emit(self.sound, data)
        line.close()

"""The screen of this computer watched, and its mouse and keyboard used, from another device of the person.

Each device needs its own permission, given on this computer. While someone watches, a sign stays over the windows with
a button that ends it. The agents have no tool for this, on purpose.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from taskfy.core.errors import ValidationError
from taskfy.link.errors import LinkError
from taskfy.link.http import StreamReply
from taskfy.ui.control_remote import ALLOWED, ControlDoor
from taskfy.ui.door import Door, number

if TYPE_CHECKING:
    from taskfy.integrations.system import loopback

logger = logging.getLogger(__name__)
LEVELS = "control.live"  # {device: "watch" or "control"}. A device that is not here may do nothing.
LAST = "control.live.last"
WATCH, CONTROL = "watch", "control"
SILENT_SECONDS = 12  # The device left without saying so.
CLOSED_SECONDS = 60  # After the person at this computer ended it.
MOST_CLIPBOARD = 1_000_000
MOST_PICTURE = 4_000_000
PHONE_SECONDS = 5
BINARY = "application/octet-stream"
REFUSED = (
    "Este aparelho não tem permissão para usar a tela deste computador. No computador, abra Tela remota e escolha o "
    "que ele pode fazer."
)
SIGN = """
QFrame#WatchSign { background: #12324f; border: 2px solid #6cb8ff; border-radius: 12px; }
QFrame#WatchSign QLabel { color: #ffffff; font-weight: 600; }
QFrame#WatchSign QPushButton { color: #ffffff; background: transparent; border: 1px solid #b5dbff;
    border-radius: 7px; padding: 4px 12px; }
QFrame#WatchSign QPushButton:hover, QFrame#WatchSign QPushButton:focus { background: #1f5686; }
"""


class WatchSign(QFrame):
    """Over every window while another device sees this screen. It can be dragged out of the way, but not hidden."""

    def __init__(self):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("WatchSign")
        self.setWindowTitle("Taskfy: tela em uso por outro aparelho")
        self.setStyleSheet(SIGN)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.text = QLabel()
        self.stop = QPushButton("Encerrar")
        self.stop.setAccessibleName("Encerrar o acesso à tela deste computador")
        self.stop.setCursor(Qt.CursorShape.ArrowCursor)
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 8, 10, 8)
        line.setSpacing(12)
        line.addWidget(self.text)
        line.addWidget(self.stop)
        self._held: QPoint | None = None

    def tell(self, name: str, controls: bool) -> None:
        shown = name if len(name) <= 32 else name[:31] + "…"
        self.text.setText(f"●  {shown} está {'usando' if controls else 'vendo'} este computador")
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 10)
        self.show()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._held = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._held is None:
            return
        wanted = event.globalPosition().toPoint() - self._held
        # It never leaves the screens.
        place = QGuiApplication.screenAt(event.globalPosition().toPoint()) or QGuiApplication.primaryScreen()
        area = place.availableGeometry()
        self.move(
            max(area.left(), min(wanted.x(), area.right() - self.width())),
            max(area.top(), min(wanted.y(), area.bottom() - self.height())),
        )

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._held = None


class Session:
    def __init__(self, device_id: str, controls: bool):
        # These bring numpy, which the start of the program does not wait for.
        from taskfy.integrations.system import hands
        from taskfy.link.screen_stream import ScreenStream

        self.key = secrets.token_hex(16)
        self.device_id, self.controls = device_id, controls
        self.stream = ScreenStream()
        self.hands = hands.Hands()
        self.listener: loopback.Listener | None = None
        self.seen = time.monotonic()
        self.acting = threading.Lock()  # Clicks arrive in order, and none after the end.
        self.ended = False

    def close(self) -> None:
        with self.acting:
            self.ended = True
            self.hands.let_go()
            if self.listener:
                self.listener.close()
        self.stream.close()


class ScreenDoor(Door):
    """Answers `/controle/ao-vivo`, for one device at a time, and receives the screen of the phone."""

    allowed_key = ALLOWED
    refusal = ControlDoor.refusal
    changed = Signal()  # Someone began or stopped watching, or a permission changed.
    began = Signal(str, bool)  # Who, and whether it may touch.
    phone_showed = Signal(str, str, QImage)  # Device, its name and the image. A null image when it stopped.
    _review = Signal()

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.link = services.link
        self.session: Session | None = None
        self._lock = threading.RLock()
        self._closed_until: dict[str, float] = {}
        self._levels = self._read_levels()
        self._phones: dict[str, float] = {}
        self._refused_phones: dict[str, float] = {}
        self.sign = WatchSign()
        self.sign.stop.clicked.connect(self.stop)
        self._review.connect(self._show)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._look)
        self._shown = ""
        for method, path, handler in (
            ("POST", "/controle/ao-vivo/abrir", self._open),
            ("GET", "/controle/ao-vivo/quadro", self._frame),
            ("POST", "/controle/ao-vivo/mao", self._touch),
            ("GET", "/controle/ao-vivo/som", self._sound),
            ("POST", "/controle/ao-vivo/copiar", self._clipboard),
            ("POST", "/controle/ao-vivo/fechar", self._leave),
        ):
            self.link.routes.add(method, path, self._away(handler))
        # The phone shows its own screen because the person started it there. It asks for nothing from this computer.
        self.link.routes.add("POST", "/celular/tela", self._phone_picture)

    # The permissions

    def _read_levels(self) -> dict[str, str]:
        try:
            saved = json.loads(self._settings.get(LEVELS) or "{}")
        except ValueError:
            saved = {}
        saved = saved if isinstance(saved, dict) else {}
        return {str(key): value for key, value in saved.items() if value in (WATCH, CONTROL)}

    def level(self, device_id: str) -> str:
        return self._levels.get(device_id, "")

    def allow(self, device_id: str, level: str) -> None:
        """Only from a click on this computer."""
        levels = {key: value for key, value in self._levels.items() if key != device_id}
        if level in (WATCH, CONTROL):
            levels[device_id] = level
        self._settings.set(LEVELS, json.dumps(levels))
        self._levels = levels
        self._closed_until.pop(device_id, None)
        session = self.session
        if session and session.device_id == device_id and session.controls != (level == CONTROL):
            self._end(session)
        self.changed.emit()

    def review_devices(self) -> None:
        """A device that left the group loses the permission, also for the day it comes back."""
        known = {peer.device_id for peer in self.link.devices()}
        for device_id in [key for key in self._levels if key not in known]:
            self.allow(device_id, "")

    def last(self) -> dict:
        try:
            saved = json.loads(self._settings.get(LAST) or "{}")
        except ValueError:
            saved = {}
        return saved if isinstance(saved, dict) else {}

    def name_of(self, device_id: str) -> str:
        return next((peer.name for peer in self.link.devices() if peer.device_id == device_id), "Outro aparelho")

    # What the device asks. These run in the threads of the connection.

    def _open(self, request) -> dict:
        from taskfy.integrations.system.loopback import RATE

        device_id = request.device_id
        level = self.level(device_id)
        if not level:
            raise LinkError(REFUSED, 403)
        left = self._closed_until.get(device_id, 0) - time.monotonic()
        if left > 0:
            raise LinkError(f"Quem está no computador encerrou o acesso. Tente de novo em {round(left) or 1} segundos.", 403)
        with self._lock:
            known = self.session
            if known and known.device_id != device_id:
                raise LinkError(f"{self.name_of(known.device_id)} já está usando a tela deste computador.", 409)
            if known:
                known.close()
            session = self.session = Session(device_id, level == CONTROL)
        self._review.emit()
        screens = session.stream.screens()
        return {"session": session.key, "control": session.controls, "screens": screens, "rate": RATE}

    def _current(self, request, key: object) -> Session:
        session = self.session
        if (
            not session
            or session.ended
            or session.device_id != request.device_id
            or not secrets.compare_digest(session.key.encode(), str(key or "").encode())
        ):
            raise LinkError("O acesso à tela terminou.", 410)
        if self.level(request.device_id) != (CONTROL if session.controls else WATCH):
            raise LinkError(REFUSED, 403)
        session.seen = time.monotonic()
        return session

    def _frame(self, request) -> StreamReply:
        query = request.query
        session = self._current(request, query.get("session"))
        data = session.stream.next(
            number(query.get("screen", 0), "tela"), query.get("kind", "even"), number(query.get("seen", 0), "imagem")
        )
        if session.ended:
            raise LinkError("O acesso à tela terminou.", 410)
        session.seen = time.monotonic()
        return StreamReply([data], BINARY)

    def _touching(self, request, data: dict) -> Session:
        session = self._current(request, data.get("session"))
        if not session.controls:
            raise LinkError("Este aparelho só pode ver a tela deste computador.", 403)
        return session

    def _touch(self, request) -> dict:
        data = request.json()
        session = self._touching(request, data)
        monitor = session.stream.monitor(number(data.get("screen", 0), "tela"))
        with session.acting:
            if session.ended:
                raise LinkError("O acesso à tela terminou.", 410)
            return {"done": session.hands.act(data.get("events"), monitor)}

    def _sound(self, request) -> StreamReply:
        from taskfy.integrations.system import loopback, screen

        session = self._current(request, request.query.get("session"))
        with session.acting:
            if session.ended:
                raise LinkError("O acesso à tela terminou.", 410)
            if session.listener is None:
                session.listener = loopback.Listener()
        last, data = session.listener.after(number(request.query.get("seen", 0), "som"))
        return StreamReply([screen.pack({"last": last, "failed": session.listener.failed}, [data])], BINARY)

    def _clipboard(self, request) -> dict:
        data = request.json()
        self._touching(request, data)
        text = data.get("text")
        if text is None:
            return {"text": self._in_interface(lambda: QGuiApplication.clipboard().text())[:MOST_CLIPBOARD]}
        if not isinstance(text, str) or len(text) > MOST_CLIPBOARD:
            raise ValidationError("Este texto é grande demais para copiar.")
        self._in_interface(lambda: QGuiApplication.clipboard().setText(text))
        return {}

    def _leave(self, request) -> dict:
        self._end(self._current(request, request.json().get("session")))
        return {}

    # This side

    def _end(self, session: Session) -> None:
        with self._lock:
            if self.session is session:
                self.session = None
        session.close()
        self._review.emit()

    def stop(self) -> None:
        """The person at this computer wants it to end now."""
        if session := self.session:
            self._closed_until[session.device_id] = time.monotonic() + CLOSED_SECONDS
            self._end(session)

    def close(self) -> None:
        self._timer.stop()
        if session := self.session:
            self._end(session)
        self.sign.close()
        self.sign.deleteLater()

    def _show(self) -> None:
        session = self.session
        key = session.key if session else ""
        if key == self._shown:
            return
        self._shown = key
        if session:
            name = self.name_of(session.device_id)
            self._settings.set(LAST, json.dumps(self.last() | {session.device_id: datetime.now(UTC).isoformat()}))
            self.sign.tell(name, session.controls)
            self._timer.start()
            self.began.emit(name, session.controls)
        else:
            self.sign.hide()
        self.changed.emit()

    def _look(self) -> None:
        now = time.monotonic()
        if session := self.session:
            if now - session.seen > SILENT_SECONDS or not self.link.running() or not self.allowed():
                self._end(session)
            else:
                self.sign.show()
                self.sign.raise_()  # Another window may also want to be over all of them.
        for device_id in [key for key, seen in self._phones.items() if now - seen > PHONE_SECONDS]:
            self._phone_left(device_id)
        if not self.session and not self._phones:
            self._timer.stop()

    # The screen of the phone, only to look at

    def _phone_picture(self, request) -> dict:
        body = request.body
        device_id = request.device_id
        if not body:
            self._in_interface(lambda: self._phone_left(device_id))
            return {"go": False}
        if len(body) > MOST_PICTURE or body[:2] != b"\xff\xd8":
            raise ValidationError("Pedido inválido.")
        if self._refused_phones.get(device_id, 0) > time.monotonic():
            return {"go": False}
        image = QImage.fromData(body, "JPG")
        if image.isNull():
            raise ValidationError("Pedido inválido.")
        self._in_interface(lambda: self._phone_arrived(device_id, image))
        return {"go": self._refused_phones.get(device_id, 0) <= time.monotonic()}

    def _phone_arrived(self, device_id: str, image: QImage) -> None:
        self._phones[device_id] = time.monotonic()
        self._timer.start()
        self.phone_showed.emit(device_id, self.name_of(device_id), image)

    def _phone_left(self, device_id: str) -> None:
        if self._phones.pop(device_id, None) is not None:
            self.phone_showed.emit(device_id, self.name_of(device_id), QImage())

    def stop_phone(self, device_id: str) -> None:
        """The phone learns it in the answer to its next image."""
        self._refused_phones[device_id] = time.monotonic() + PHONE_SECONDS
        self._phone_left(device_id)

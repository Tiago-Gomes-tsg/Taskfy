"""The screen of this computer watched, and its mouse and keyboard used, from another device of the person.

Each device needs its own permission, given on this computer: one that stays, chosen in the page, or one for a single
time, when the device asks and the person here accepts. While someone watches, a sign stays over the windows with
a button that ends it. The agents have no tool for this, on purpose.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import secrets
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from taskfy.core.errors import ValidationError
from taskfy.core.private_text import is_private
from taskfy.integrations.system import full_access
from taskfy.integrations.system.full_access import FullAccess
from taskfy.link import signing
from taskfy.link.errors import LinkError
from taskfy.link.http import FileReply, StreamReply
from taskfy.ui.control_remote import ALLOWED, ControlDoor
from taskfy.ui.door import Door, number
from taskfy.ui.icons.icon_loader import svg_path
from taskfy.ui.image_utils import read_image
from taskfy.ui.phone_door import MAX_PIXELS, is_secret, need_phone, pack

if TYPE_CHECKING:
    from taskfy.integrations.system import loopback

logger = logging.getLogger(__name__)
LEVELS = "control.live"  # {device: "watch" or "control"}. A device that is not here may do nothing.
LAST = "control.live.last"
KEYS = "control.live.keys"  # The public key that each device offered for the full access.
ASK = "control.live.ask"  # Whether a device without permission may ask for it. Only a click here answers.
WATCH, CONTROL = "watch", "control"
SILENT_SECONDS = 12  # The device left without saying so.
CLOSED_SECONDS = 60  # After the person at this computer ended it.
GRACE_SECONDS = 300  # The connection fell. The device that was accepted once may come back.
ASKED_SECONDS = 4  # The device stopped waiting for the answer.
MOST_CLIPBOARD = 1_000_000
MOST_PICTURE = 4_000_000
MOST_FILES = 100
PHONE_SECONDS = 5
REFUSED_PHONE_SECONDS = 60  # After the person closed the image of a phone here.
# What this version does that the first one did not.
CAN = ("hold", "copy", "files")
OURS = "application/x-taskfy-live"
BINARY = "application/octet-stream"
REFUSED = (
    "Este aparelho não tem permissão para usar a tela deste computador. No computador, abra Tela remota e escolha o "
    "que ele pode fazer."
)
SIGN = """
QFrame#WatchSign, QFrame#AskSign { background: #12324f; border: 2px solid #6cb8ff; border-radius: 12px; }
QFrame#WatchSign QLabel, QFrame#AskSign QLabel#AskTitle { color: #ffffff; font-weight: 600; }
QFrame#AskSign QLabel, QFrame#AskSign QCheckBox { color: #ffffff; background: transparent; }
QFrame#AskSign QLabel#AskTitle { font-size: 16px; }
QFrame#AskSign QCheckBox::indicator { width: 17px; height: 17px; border: 2px solid #b5dbff; border-radius: 5px;
    background: #0b2136; }
QFrame#AskSign QCheckBox::indicator:checked { background: #9bd0ff; image: url("CHECK"); }
QFrame#WatchSign QPushButton, QFrame#AskSign QPushButton { color: #ffffff; background: transparent;
    border: 1px solid #b5dbff; border-radius: 7px; padding: 4px 12px; }
QFrame#AskSign QPushButton { padding: 8px 14px; }
QFrame#AskSign QPushButton#AskMain { color: #06243d; background: #9bd0ff; font-weight: 600; }
QFrame#AskSign QPushButton:disabled { color: #9fb4c6; background: transparent; border-color: #47637c; }
QFrame#WatchSign QPushButton:hover, QFrame#WatchSign QPushButton:focus, QFrame#AskSign QPushButton:hover,
    QFrame#AskSign QPushButton:focus { color: #ffffff; background: #1f5686; }
""".replace("CHECK", svg_path("qss_check").as_posix())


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
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.stop = QPushButton("Encerrar")
        self.stop.setAccessibleName("Encerrar o acesso à tela deste computador")
        self.stop.setCursor(Qt.CursorShape.ArrowCursor)
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 8, 10, 8)
        line.setSpacing(12)
        line.addWidget(self.text)
        line.addWidget(self.stop)
        self._held: QPoint | None = None

    def tell(self, name: str, controls: bool, listens: bool = False) -> None:
        shown = name if len(name) <= 32 else name[:31] + "…"
        sound = " e ouvindo o som" if listens else ""
        self.text.setText(f"●  {shown} está {'usando' if controls else 'vendo'} este computador{sound}")
        self.adjustSize()
        if self.isVisible():  # The person may have dragged it.
            return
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


class AskSign(QFrame):
    """Over every window, a device asks to see or to use this computer. Nothing happens without a click here."""

    answered = Signal(str, bool)  # The level, empty when refused, and whether it stays for the next times.

    def __init__(self):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("AskSign")
        self.setWindowTitle("Taskfy: pedido para usar este computador")
        self.setStyleSheet(SIGN)
        self.setFixedWidth(460)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("AskTitle")
        self.title.setWordWrap(True)
        self.about = QLabel(
            "Quem estiver com esse aparelho vai ver tudo o que estiver aberto aqui e pode ouvir o som. Se puder controlar, também usa o mouse, "
            "o teclado e o que for copiado. Só aceite se foi você que pediu. Dá para encerrar quando quiser."
        )
        self.about.setWordWrap(True)
        self.always = QCheckBox("Deixar sempre, sem perguntar de novo")
        self.refuse = QPushButton("Recusar")
        self.see = QPushButton("Só ver")
        self.use = QPushButton("Deixar controlar")
        self.use.setObjectName("AskMain")
        for part, level in ((self.refuse, ""), (self.see, WATCH), (self.use, CONTROL)):
            part.setAutoDefault(False)
            part.clicked.connect(lambda _on=False, chosen=level: self.answered.emit(chosen, self.always.isChecked()))
        ends = QHBoxLayout()
        ends.setSpacing(8)
        ends.addWidget(self.refuse)
        ends.addStretch(1)
        ends.addWidget(self.see)
        ends.addWidget(self.use)
        lines = QVBoxLayout(self)
        lines.setContentsMargins(18, 16, 18, 16)
        lines.setSpacing(12)
        for part in (self.title, self.about, self.always):
            lines.addWidget(part)
        lines.addLayout(ends)
        self._ready = QTimer(self)
        self._ready.setSingleShot(True)
        self._ready.setInterval(700)
        self._ready.timeout.connect(lambda: self._enable(True))

    def _enable(self, on: bool) -> None:
        self.see.setEnabled(on)
        self.use.setEnabled(on)

    def ask(self, name: str, turns_on: bool = False) -> None:
        self.always.setText(
            "Deixar sempre (liga também o controle deste PC para todos os seus aparelhos)"
            if turns_on
            else "Deixar sempre, sem perguntar de novo"
        )
        shown = name if len(name) <= 60 else name[:59] + "…"
        self.title.setText(f"{shown} quer usar este computador")
        self.always.setChecked(False)
        # It opens by itself, maybe under a click that was meant for something else.
        self._enable(False)
        self._ready.start()
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        self.show()
        self.raise_()


class _Asked:
    """One device waiting for the answer of who is at this computer."""

    def __init__(self, device_id: str):
        self.device_id = device_id
        self.seen = time.monotonic()
        self.done = threading.Event()


class Session:
    def __init__(self, device_id: str, controls: bool, full: FullAccess | None = None):
        # These bring numpy, which the start of the program does not wait for.
        from taskfy.integrations.system import hands
        from taskfy.link.screen_stream import ScreenStream

        self.key = secrets.token_hex(16)
        self.device_id, self.controls = device_id, controls
        self.full = full
        self.stream = ScreenStream(full)
        self.hands = hands.Hands()
        self.listener: loopback.Listener | None = None
        self.seen = time.monotonic()
        self.acting = threading.Lock()  # Clicks arrive in order, and none after the end.
        self.ended = False
        self.files: list[Path] = []  # The ones that were copied here when the device asked for them.

    def close(self) -> None:
        with self.acting:
            self.ended = True
            self.hands.let_go()
            if self.listener:
                self.listener.close()
        self.stream.close()
        if self.full:
            self.full.close()


class ScreenDoor(Door):
    """Answers `/controle/ao-vivo`, for one device at a time, and receives the screen of the phone."""

    allowed_key = ALLOWED
    refusal = ControlDoor.refusal
    changed = Signal()  # Someone began or stopped watching, or a permission changed.
    asked = Signal(str)  # Who wants to enter.
    began = Signal(str, bool)  # Who, and whether it may touch.
    phone_showed = Signal(str, str, QImage)  # Device, its name and the image. A null image when it stopped.
    _review = Signal()
    _somebody_asked = Signal()
    _stopped_there = Signal()  # The button of the sign over the lock screen.

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.link = services.link
        self.session: Session | None = None
        self._lock = threading.RLock()
        self._closed_until: dict[str, float] = {}
        self._levels = self._read_levels()
        self._passes: dict[str, tuple[str, float]] = {}  # Accepted for one time: what it may do, and until when.
        self._asked: _Asked | None = None
        self._phones: dict[str, float] = {}
        self._refused_phones: dict[str, float] = {}
        self.sign = WatchSign()
        self.sign.stop.clicked.connect(self.stop)
        self.asking = AskSign()
        self.asking.answered.connect(self._answer)
        self._somebody_asked.connect(self._show_asked)
        self._review.connect(self._show)
        self._stopped_there.connect(self.stop)
        self._copied_soon = QTimer(self)
        self._copied_soon.setSingleShot(True)
        self._copied_soon.setInterval(150)  # Some programs write it in several steps.
        self._copied_soon.timeout.connect(self._copied_here)
        QGuiApplication.clipboard().dataChanged.connect(lambda: self.session and self._copied_soon.start())
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._look)
        self._shown = ""
        for method, path, handler in (
            ("POST", "/controle/ao-vivo/pedir", self._ask),
            ("POST", "/controle/ao-vivo/abrir", self._open),
            ("GET", "/controle/ao-vivo/quadro", self._frame),
            ("POST", "/controle/ao-vivo/mao", self._touch),
            ("GET", "/controle/ao-vivo/som", self._sound),
            ("POST", "/controle/ao-vivo/copiar", self._clipboard),
            ("GET", "/controle/ao-vivo/arquivo", self._file),
            ("POST", "/controle/ao-vivo/fechar", self._leave),
        ):
            # Each one asks `permitted`, which also looks at the switch of the whole control.
            self.link.routes.add(method, path, handler)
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

    def permitted(self, device_id: str) -> str:
        """What this device may do now."""
        level, until = self._passes.get(device_id, ("", 0.0))
        if level and time.monotonic() < until:
            return level
        return self.level(device_id) if self.allowed() else ""

    def may_ask(self) -> bool:
        return self._settings.get_bool(ASK, True)

    def allow(self, device_id: str, level: str) -> None:
        """Only from a click on this computer."""
        levels = {key: value for key, value in self._levels.items() if key != device_id}
        if level in (WATCH, CONTROL):
            levels[device_id] = level
        self._settings.set(LEVELS, json.dumps(levels))
        self._levels = levels
        self._closed_until.pop(device_id, None)
        self._passes.pop(device_id, None)
        if level != CONTROL and device_id in full_access.state().keys:
            threading.Thread(target=self.forget_full, args=(device_id,), daemon=True).start()
        session = self.session
        if session and session.device_id == device_id and self.permitted(device_id) != _level_of(session):
            self._end(session)
        self.changed.emit()

    def review_devices(self) -> None:
        """A device that left the group loses the permission, also for the day it comes back."""
        known = {peer.device_id for peer in self.link.devices()}
        for device_id in [key for key in {**self._levels, **self._passes} if key not in known]:
            self.allow(device_id, "")

    def last(self) -> dict:
        return self._read(LAST)

    def _read(self, name: str) -> dict:
        try:
            saved = json.loads(self._settings.get(name) or "{}")
        except ValueError:
            saved = {}
        return saved if isinstance(saved, dict) else {}

    # The full access. Who may is written by the administrator, and here is only what the device offered.

    def full_key(self, device_id: str) -> str:
        return str(self._read(KEYS).get(device_id) or "")

    def _offered(self, device_id: str, key: object) -> str:
        if not isinstance(key, str) or not signing.is_point(key):
            return ""
        if self.full_key(device_id) != key:
            self._settings.set(KEYS, json.dumps(self._read(KEYS) | {device_id: key}))
            self._review.emit()
        return key

    def forget_full(self, device_id: str) -> bool:
        """Taking power away needs no administrator. False when the helper did not answer."""
        session = self.session
        if session and session.full and session.full.challenge:
            return session.full.forget(device_id)
        return full_access.forget(device_id)

    def name_of(self, device_id: str) -> str:
        return next((peer.name for peer in self.link.devices() if peer.device_id == device_id), "Outro aparelho")

    # What the device asks. These run in the threads of the connection.

    def _check_closed(self, device_id: str) -> None:
        left = self._closed_until.get(device_id, 0) - time.monotonic()
        if left > 0:
            raise LinkError(f"Quem está no computador não aceitou ou encerrou o acesso. Tente de novo em {round(left) or 1} segundos.", 403)

    def _ask(self, request) -> dict:
        """The device waits here, a second at a time, for the click of who is at this computer."""
        device_id = request.device_id
        self._check_closed(device_id)
        if self.permitted(device_id):
            return {"state": "allowed"}
        if not self.may_ask():
            raise LinkError(REFUSED, 403)
        with self._lock:
            if self.session and self.session.device_id != device_id:
                raise LinkError(f"{self.name_of(self.session.device_id)} já está usando a tela deste computador.", 409)
            asked = self._asked
            if asked and asked.device_id != device_id:
                raise LinkError("Outro aparelho está pedindo para entrar agora. Tente de novo em instantes.", 409)
            if not asked:
                asked = self._asked = _Asked(device_id)
                self._somebody_asked.emit()
            asked.seen = time.monotonic()
        asked.done.wait(1)
        self._check_closed(device_id)
        return {"state": "allowed" if self.permitted(device_id) else "waiting"}

    def _open(self, request) -> dict:
        from taskfy.integrations.system.loopback import RATE

        device_id = request.device_id
        with self._lock:
            self._check_closed(device_id)
            level = self.permitted(device_id)
            if not level:
                raise LinkError(REFUSED if self.allowed() else self.refusal, 403)
            known = self.session
            if known and known.device_id != device_id:
                raise LinkError(f"{self.name_of(known.device_id)} já está usando a tela deste computador.", 409)
            if known:
                known.close()
            key = self._offered(device_id, request.json().get("key")) if level == CONTROL else ""
            full = FullAccess(device_id, key, self._stopped_there.emit) if key else None
            session = self.session = Session(device_id, level == CONTROL, full)
            if device_id in self._passes:
                self._passes[device_id] = (level, math.inf)  # While it lasts.
        try:
            # The sign and the record come before the first image, however short the visit is.
            self._in_interface(self._show)
        except LinkError:
            self._end(session)
            raise
        screens = session.stream.screens()
        return {"session": session.key, "control": session.controls, "screens": screens, "rate": RATE, "can": CAN}

    def _current(self, request, key: object) -> Session:
        session = self.session
        if (
            not session
            or session.ended
            or session.device_id != request.device_id
            or not secrets.compare_digest(session.key.encode(), str(key or "").encode())
        ):
            raise LinkError("O acesso à tela terminou.", 410)
        if self.permitted(request.device_id) != _level_of(session):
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
        signed = data.get("signed")
        if isinstance(signed, dict):
            try:
                data = json.loads(str(signed.get("text")))
            except ValueError:
                data = None
            if not isinstance(data, dict):
                raise ValidationError("Pedido inválido.")
        monitor = session.stream.monitor(number(data.get("screen", 0), "tela"))
        with session.acting:
            if session.ended:
                raise LinkError("O acesso à tela terminou.", 410)
            if signed and session.full and (done := session.full.act(signed)) is not None:
                return {"done": done}
            return {"done": session.hands.act(data.get("events"), monitor)}

    def _sound(self, request) -> StreamReply:
        from taskfy.integrations.system import loopback, screen

        session = self._current(request, request.query.get("session"))
        with session.acting:
            if session.ended:
                raise LinkError("O acesso à tela terminou.", 410)
            if session.listener is None:
                session.listener = loopback.Listener()
                self._review.emit()
        last, data = session.listener.after(number(request.query.get("seen", 0), "som"))
        return StreamReply([screen.pack({"last": last, "failed": session.listener.failed}, [data])], BINARY)

    def _clipboard(self, request) -> dict:
        data = request.json()
        session = self._touching(request, data)
        text, image, files = data.get("text"), data.get("image"), data.get("files")
        if text is None and image is None and files is None:
            return self._in_interface(lambda: self._read_copied(session))
        mime = QMimeData()
        mime.setData(OURS, b"1")
        if image is not None:
            mime.setImageData(_read_image(image))
        elif files is not None:
            mime.setUrls([QUrl.fromLocalFile(str(path)) for path in self._received(files)])
        elif not isinstance(text, str) or len(text) > MOST_CLIPBOARD:
            raise ValidationError("Este texto é grande demais para copiar.")
        else:
            mime.setText(text)
        self._in_interface(lambda: QGuiApplication.clipboard().setMimeData(mime))
        return {}

    def _received(self, files: object) -> list[Path]:
        """Files that the device has just sent, to paste wherever the person wants."""
        if not isinstance(files, list) or not 0 < len(files) <= MOST_FILES:
            raise ValidationError("Pedido inválido.")
        found = [self.link.received(str(sha256)) for sha256 in files]
        if None in found:
            raise LinkError("Um dos arquivos não chegou inteiro. Envie de novo.", 404)
        return found

    def _read_copied(self, session: Session) -> dict:
        mime = QGuiApplication.clipboard().mimeData()
        session.files = []
        if not mime:
            return {"text": ""}
        if mime.hasUrls():
            paths = [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()][:MOST_FILES]
            session.files = [path for path in paths if path.is_file()]
            if paths:
                return {
                    "text": "",
                    "files": [{"name": path.name, "size": path.stat().st_size} for path in session.files],
                    "folders": len(paths) - len(session.files),
                }
        if mime.hasImage() and not mime.text().strip():
            image = QGuiApplication.clipboard().image()
            if not image.isNull() and image.width() * image.height() <= MAX_PIXELS:
                return {"text": "", "image": base64.b64encode(pack(image)[0]).decode()}
        return {"text": mime.text()[:MOST_CLIPBOARD]}

    def _file(self, request) -> FileReply:
        """One of the files that the person copied here while using this computer from there."""
        session = self._touching(request, request.query)
        index = number(request.query.get("index", 0), "arquivo")
        path = session.files[index] if 0 <= index < len(session.files) else None
        # The person may have copied other files since then.
        if not path or path.name != request.query.get("name") or not path.is_file():
            raise LinkError("Este arquivo não está mais copiado no computador.", 404)
        return FileReply(path)

    def _leave(self, request) -> dict:
        data = request.json()
        session = self._current(request, data.get("session"))
        self._end(session, back=bool(data.get("back")))
        return {}

    # This side

    def _end(self, session: Session, *, back: bool = False) -> None:
        with self._lock:
            if self.session is session:
                self.session = None
                level, _until = self._passes.pop(session.device_id, ("", 0))
                if back and level:
                    self._passes[session.device_id] = (level, time.monotonic() + GRACE_SECONDS)
        session.close()
        self._review.emit()

    def stop(self) -> None:
        """The person at this computer wants it to end now."""
        with self._lock:
            session = self.session
            if session:
                self._closed_until[session.device_id] = time.monotonic() + CLOSED_SECONDS
                self._end(session)

    def close(self) -> None:
        self._timer.stop()
        if session := self.session:
            self._end(session)
        for sign in (self.sign, self.asking):
            sign.close()
            sign.deleteLater()

    def _show_asked(self) -> None:
        if asked := self._asked:
            self.asking.ask(self.name_of(asked.device_id), not self.allowed())
            self._timer.start()
            self.asked.emit(self.name_of(asked.device_id))

    def _answer(self, level: str, always: bool) -> None:
        with self._lock:
            asked, self._asked = self._asked, None
        self.asking.hide()
        if not asked:
            return
        device_id = asked.device_id
        if not level:
            self._closed_until[device_id] = time.monotonic() + CLOSED_SECONDS
        elif always:
            self._settings.set_bool(ALLOWED, True)
            self.allow(device_id, level)
        else:
            self._passes[device_id] = (level, time.monotonic() + CLOSED_SECONDS)
        asked.done.set()

    def _copied_here(self) -> None:
        """Tell the device that there is something new to paste there. What seems a password stays here."""
        session = self.session
        mime = QGuiApplication.clipboard().mimeData()
        if not session or not session.controls or not mime or mime.hasFormat(OURS) or is_secret(mime):
            return
        if not (mime.hasText() and is_private(mime.text())):
            session.stream.tell_copied()

    def _show(self) -> None:
        session = self.session
        key = session.key if session else ""
        if key == self._shown:
            if session and session.listener:
                self.sign.tell(self.name_of(session.device_id), session.controls, True)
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
            if now - session.seen > SILENT_SECONDS:
                self._end(session, back=True)
            elif not self.link.running() or self.permitted(session.device_id) != _level_of(session):
                self._end(session)
            else:
                self.sign.show()
                self.sign.raise_()  # Another window may also want to be over all of them.
        for device_id in [key for key, seen in self._phones.items() if now - seen > PHONE_SECONDS]:
            self._phone_left(device_id)
        if (asked := self._asked) and now - asked.seen > ASKED_SECONDS:
            self._asked = None
            self.asking.hide()
        if not self.session and not self._phones and not self._asked:
            self._timer.stop()

    # The screen of the phone, only to look at

    def _phone_picture(self, request) -> dict:
        body = request.body
        device_id = request.device_id
        need_phone(self.link, device_id)
        if not body:
            self._in_interface(lambda: self._phone_left(device_id))
            return {"go": False}
        if len(body) > MOST_PICTURE or body[:2] != b"\xff\xd8":
            raise ValidationError("Pedido inválido.")
        if self._refused_phones.get(device_id, 0) > time.monotonic():
            return {"go": False}
        image = read_image(body, ("jpeg",))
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
        self._refused_phones[device_id] = time.monotonic() + REFUSED_PHONE_SECONDS
        self._phone_left(device_id)


def _level_of(session: Session) -> str:
    return CONTROL if session.controls else WATCH


def _read_image(data: object) -> QImage:
    try:
        image = read_image(base64.b64decode(str(data), validate=True), ("jpeg", "png"))
    except ValueError:
        image = QImage()
    if image.isNull() or image.width() * image.height() > MAX_PIXELS:
        raise ValidationError("Não consegui copiar esta imagem.")
    return image

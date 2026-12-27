"""The phone and this computer together: what is copied in one pasted in the other, and its ring.

Everything goes straight between devices of the group. Each part is off until the person turns it on, here and on
the phone, and what looks like a code or a password does not travel by itself.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QBuffer, QIODevice, QMimeData, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage

from taskfy.core.errors import ValidationError
from taskfy.core.private_text import is_private
from taskfy.link.errors import LinkError
from taskfy.link.http import StreamReply
from taskfy.link.phones import Phones
from taskfy.link.reminders import Reminders
from taskfy.ui.door import Door
from taskfy.ui.image_utils import read_image
from taskfy.ui.utils.worker import run_in_background

CLIP = "phone.clip"
MAX_TEXT = 100_000
MAX_PIXELS = 40_000_000
SMALL_PNG = 6_000_000
OURS = "application/x-taskfy-phone"
_WINDOWS = 'application/x-qt-windows-mime;value="{}"'
# How password managers ask the programs that watch the clipboard to leave something alone.
_SECRET = [_WINDOWS.format(name) for name in ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")]
_HISTORY = [_WINDOWS.format(name) for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")]
_LINK = re.compile(r"https?://\S+")


def need_phone(link, device_id: str) -> None:
    if not any(peer.device_id == device_id and peer.kind == "phone" for peer in link.devices()):
        raise LinkError("Isto é só para celulares.", 403)


def is_secret(mime: QMimeData) -> bool:
    if any(mime.hasFormat(name) for name in _SECRET):
        return True
    return any(mime.hasFormat(name) and not any(mime.data(name).data()) for name in _HISTORY)


def pack(image: QImage) -> tuple[bytes, str]:
    """The picture ready to travel. A photo that is heavy as PNG goes as JPEG."""

    def save(kind: str, quality: int) -> bytes:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, kind, quality)
        return buffer.data().data()

    data = save("PNG", -1)
    if len(data) <= SMALL_PNG or image.hasAlphaChannel():
        return data, "image/png"
    return save("JPEG", 90), "image/jpeg"


class PhoneDoor(Door):
    allowed_key = CLIP
    refusal = "Ligue Copiar e colar em Celular, no Taskfy do computador."

    changed = Signal()  # The switch or a phone that arrived.
    said = Signal(str, str)  # A message for the person and, when it is a link, the address to open.
    _told = Signal(str, object)

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.link = services.link
        self.phones = Phones(self.wants, self._told.emit, self.link.running)
        self._told.connect(self._hear)
        self._reminders = Reminders(self.link.sync, services.schedule_service, lambda: self.link.tell("data"))
        self._reading = False
        self._tasks_told = False
        self._tasks_soon = self._timer(1500, self.tell_tasks)
        self._last: object = None
        self._look = self._timer(300, self._copied)
        routes = self.link.routes
        routes.add("POST", "/celular/ligacao", self._serve_line)
        routes.add("POST", "/celular/copiar", self._here(self._take_text))
        routes.add("POST", "/celular/copiar/imagem", self._away(self._take_image))
        routes.add("GET", "/celular/imagem/<name>", self._away(self._give_image))
        QGuiApplication.clipboard().dataChanged.connect(self._clipboard_changed)

    def _timer(self, wait: int, run) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(wait)
        timer.timeout.connect(run)
        return timer

    # The switches

    def wants(self) -> dict[str, bool]:
        return {"clip": self._settings.get_bool(CLIP)}

    def turn(self, key: str, on: bool) -> None:
        self._settings.set_bool(key, on)
        if key == CLIP and not on:
            self.phones.drop_copied()
        self.phones.review()
        self.changed.emit()

    # The phone

    def devices(self) -> list:
        return [peer for peer in self.link.devices() if peer.kind == "phone"]

    def review_devices(self) -> None:
        self.phones.forget({peer.device_id for peer in self.link.devices()})
        self.changed.emit()

    def _serve_line(self, request) -> dict:
        need_phone(self.link, request.device_id)
        self.link.saw(request.device_id)
        # The phone may be with the app closed, so it also learns here which computers left the group.
        return self.phones.answer(request.device_id, request.json()) | {"removed": self.link.store.removed()}

    def _hear(self, subject: str, value: object) -> None:
        if subject == "result":
            if text := value["text"]:
                self.said.emit(text, "")
        else:
            self.changed.emit()
            if not self._tasks_told and self.phones.wants_tasks():
                self.tell_tasks()

    # The deadlines, so that the phone warns right with its app closed

    def tasks_changed(self) -> None:
        self._tasks_soon.start()

    def tell_tasks(self) -> None:
        """Also once a minute: the agent and the other computers change tasks too."""
        if self._reading or not self.phones.wants_tasks():
            return
        self._reading = True

        def told(tasks: dict) -> None:
            self._reading, self._tasks_told = False, True
            self.phones.set_tasks(tasks)

        def failed(_message: str) -> None:
            self._reading = False

        run_in_background(self, self._reminders.read, told, failed)

    def ring(self, phone: str, on: bool = True) -> None:
        self._need_online(phone)
        if on and not self.phones.allows(phone, "ring"):
            raise ValidationError("Ligue Achar meu celular no Taskfy do celular, em Mais, Celular e computador.")
        self.phones.push(phone, "ring" if on else "quiet")

    def _need_online(self, phone: str) -> None:
        if not self.link.online(phone) or not self.phones.met(phone):
            raise ValidationError("O celular não está ligado ao computador agora.")

    def _need_receiver(self) -> None:
        self._require_allowed()
        if not self._receivers():
            raise ValidationError("Ligue Copiar e colar no Taskfy do celular, em Mais, Celular e computador.")

    def send_text(self, text: str) -> None:
        self._need_receiver()
        self._push(text=text[:MAX_TEXT])

    # What was copied here

    def _receivers(self) -> list[str]:
        return [peer.device_id for peer in self.devices() if self.phones.allows(peer.device_id, "clip")]

    def _clipboard_changed(self) -> None:
        if self.allowed():
            self._look.start()  # Some programs write it in several steps.

    def _copied(self) -> None:
        mime = QGuiApplication.clipboard().mimeData()
        if not mime or mime.hasFormat(OURS) or is_secret(mime) or not self.allowed():
            return
        if mime.hasText() and is_private(mime.text()):
            return
        self._send(mime, by_itself=True)

    def copied_is_private(self) -> bool:
        mime = QGuiApplication.clipboard().mimeData()
        return bool(mime and (is_secret(mime) or (mime.hasText() and is_private(mime.text()))))

    def send_copied(self) -> None:
        """The person asked for it, so nothing is held back."""
        self._need_receiver()
        mime = QGuiApplication.clipboard().mimeData()
        if not mime or not self._send(mime):
            raise ValidationError("Não há texto nem imagem copiados neste computador.")

    def _send(self, mime: QMimeData, *, by_itself: bool = False) -> bool:
        # A table copied from a spreadsheet brings a picture too, and the text is what people want.
        if mime.hasText() and mime.text().strip() and not mime.hasUrls():
            text = mime.text()
            if len(text) > MAX_TEXT:
                if by_itself:
                    return False
                raise ValidationError("O texto copiado é grande demais. Mande como arquivo, em Arquivos.")
            if not (by_itself and text == self._last):
                self._last = text
                self._push(text=text)
            return True
        if not mime.hasImage():
            return False
        image = QImage(mime.imageData())
        if image.isNull() or image.width() * image.height() > MAX_PIXELS:
            return False
        if by_itself and not self._receivers():
            return True
        run_in_background(self, lambda: pack(image), self._push_image)
        return True

    def _push_image(self, packed: object) -> None:
        data, kind = packed
        if (data, kind) != self._last:
            self._last = (data, kind)
            self._push(image=self.phones.add_image(data, kind), type=kind)

    def _push(self, **values: object) -> None:
        for phone in self._receivers():
            self.phones.push(phone, "clip", **values)

    def _give_image(self, request) -> StreamReply:
        found = self.phones.image(request.params["name"])
        if not found:
            raise LinkError("Esta imagem não está mais no computador.", 404)
        return StreamReply([found[0]], found[1])

    # What was copied on the phone

    def _name(self, device_id: str) -> str:
        return next((peer.name for peer in self.link.devices() if peer.device_id == device_id), "Celular")

    def _place(self, mime: QMimeData) -> None:
        mime.setData(OURS, b"1")  # So it does not go back to where it came from.
        QGuiApplication.clipboard().setMimeData(mime)

    def _take_text(self, request) -> dict:
        need_phone(self.link, request.device_id)
        text = request.json().get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("Não há texto para copiar.")
        if len(text) > MAX_TEXT:
            raise ValidationError("O texto é grande demais.")
        mime = QMimeData()
        mime.setText(text)
        self._place(mime)
        self._last = text
        address = text.strip() if _LINK.fullmatch(text.strip()) else ""
        what = "Link" if address else "Texto"
        self.said.emit(f"{what} de {self._name(request.device_id)}: use Ctrl+V para colar.", address)
        return {}

    def _take_image(self, request) -> dict:
        need_phone(self.link, request.device_id)
        image = read_image(request.body, ("jpeg", "png"))
        if image.isNull() or image.width() * image.height() > MAX_PIXELS:
            raise ValidationError("O computador não reconheceu esta imagem.")

        def place() -> None:
            mime = QMimeData()
            mime.setImageData(image)
            self._place(mime)

        self._in_interface(place)
        self.said.emit(f"Foto de {self._name(request.device_id)}: use Ctrl+V para colar.", "")
        return {}

"""This computer controlled by the other devices: music, sound, programs, windows, screen and power."""

from __future__ import annotations

import base64
import logging
import time

import psutil
from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.integrations.system import control, desktop
from taskfy.link.errors import LinkError
from taskfy.ui.audio_controller import AudioController, track_title
from taskfy.ui.door import Door, number

logger = logging.getLogger(__name__)
ALLOWED = "control.remote"
SCREEN = "control.screen"  # Apart, because the screen shows whatever is open.
PICTURE_SIDE = 1280
WAIT_SECONDS = 30
SHOWN_TRACKS = 500
# Said on both sides, so that the words are the same.
POWER = {
    "lock": ("Bloquear a tela", "bloquear"),
    "sleep": ("Suspender", "suspender"),
    "restart": ("Reiniciar", "reiniciar"),
    "shutdown": ("Desligar", "desligar"),
}
WAITED = ("restart", "shutdown")
AGENT = "agent"  # Who asked, when it was not another device.


def grab_screen(index: int) -> tuple[QImage, int]:
    """The image of one screen and how many there are. Only in the interface thread."""
    screens = QGuiApplication.screens()
    if not 0 <= index < len(screens):
        index = 0
    image = screens[index].grabWindow(0).toImage() if screens else QImage()
    return image, len(screens)


def picture(image: QImage) -> str:
    """JPEG in base64, small enough to follow the screen over the network."""
    if image.isNull():
        raise TaskfyError("Não foi possível ver a tela. Ela pode estar bloqueada.")
    if max(image.width(), image.height()) > PICTURE_SIDE:
        image = image.scaled(
            PICTURE_SIDE,
            PICTURE_SIDE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", 70)
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


class ControlDoor(Door):
    """Answers `/controle`. Turning off waits, so that whoever is at the computer can stop it."""

    allowed_key = ALLOWED
    refusal = (
        "O controle deste computador não está liberado. No computador, abra Aparelhos e ligue o controle"
        " pelos seus aparelhos."
    )

    warned = Signal(str, str)  # What will happen, and the device that asked.
    calmed = Signal()

    def __init__(self, services, audio: AudioController, parent=None):
        super().__init__(services.settings_service, parent)
        self.link = services.link
        self.audio = audio
        self._programs: dict[str, dict] = {}
        self._waiting = self._asker = ""
        self._until = 0.0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._finish)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(1500)
        self._soon.timeout.connect(self._finish_soon)
        self._soon_action = ""
        psutil.cpu_percent()  # The first reading only starts the count.
        for method, path, handler in (
            ("GET", "/controle", self._here(lambda _request: self.state())),
            ("POST", "/controle", self._here(self._act)),
            ("GET", "/controle/fila", self._here(lambda _request: self._queue())),
            ("GET", "/controle/programas", self._away(self._list_programs)),
            ("GET", "/controle/janelas", self._away(lambda _request: {"windows": desktop.list_windows()})),
            ("POST", "/controle/janelas", self._away(self._window)),
            ("POST", "/controle/tela", self._away(self._screen)),
        ):
            services.link.routes.add(method, path, handler)

    def state(self) -> dict:
        audio = self.audio
        track = audio.current_track()
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return {
            "music": {
                "available": audio.available() and track is not None,
                "playing": audio.is_playing(),
                "title": track_title(track) if track else "",
                "index": audio.index,
                "count": len(audio.playlist),
                "position": audio.player.position() if audio.player else 0,
                "duration": audio.duration_ms,
                "volume": audio.volume(),
            },
            "sound": control.sound(),
            "keys": control.WINDOWS,
            "cpu": round(psutil.cpu_percent()),
            "memory": round(psutil.virtual_memory().percent),
            "battery": {"percent": round(battery.percent), "charging": bool(battery.power_plugged)} if battery else None,
            "power": control.power_actions(),
            "windows": control.WINDOWS,
            "live": True,  # It shows the screen live, and receives the one of the phone.
            "screen": self._settings.get_bool(SCREEN),
            "waiting": {"action": self._waiting, "seconds": max(0, round(self._until - time.monotonic()))}
            if self._waiting
            else None,
        }

    def _queue(self) -> dict:
        return {"tracks": [track_title(path) for path in self.audio.playlist[:SHOWN_TRACKS]]}

    def _window(self, request) -> dict:
        data = request.json()
        act = desktop.ACTIONS.get(str(data.get("action") or ""))
        if act is None:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        done = act(str(data.get("id") or ""))
        return {"done": done is not False, "windows": desktop.list_windows()}

    def _screen(self, request) -> dict:
        if not self._settings.get_bool(SCREEN):
            raise LinkError("A imagem da tela não está liberada. No computador, abra Aparelhos e ligue Mostrar a tela.", 403)
        index = number(request.json().get("screen", 0), "tela")
        # Only the capture needs the interface. Shrinking it there would make the computer stutter.
        image, screens = self._in_interface(lambda: grab_screen(index))
        return {"image": picture(image), "screens": screens}

    def _list_programs(self, _request) -> dict:
        found = control.programs()
        self._programs = {item["id"]: item for item in found}
        return {"programs": found}

    def _act(self, request) -> dict:
        data = request.json()
        action, value = str(data.get("action") or ""), data.get("value")
        simple = {
            "music_toggle": self.audio.toggle_playback,
            "music_next": self.audio.next_track,
            "music_previous": self.audio.previous_track,
            "cancel": self.cancel,
        }
        if action in simple:
            simple[action]()
        elif action == "music_play":
            self.audio.play_index(number(value, "música"))
        elif action == "music_seek":
            self.audio.seek(max(0, min(self.audio.duration_ms, number(value, "posição"))))
        elif action == "music_volume":
            self.audio.set_volume(number(value, "volume"))
        elif action == "volume":
            control.set_volume(number(value, "volume"))
        elif action == "mute":
            control.set_muted(bool(value))
        elif action in control.MEDIA_KEYS:
            control.press_media_key(action)
        elif action == "open":
            # Only what this computer offered: a device never sends a path or a command.
            if str(value) not in self._programs:
                raise NotFoundError("Este programa não está mais na lista. Atualize e tente de novo.")
            control.open_program(str(value))
        elif action in POWER:
            self._power(action, request.device_id)
        else:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        return self.state()

    def _still_may(self) -> bool:
        """The person may have turned the control off, or removed the device, in the meantime."""
        return self._asker == AGENT or (
            self.allowed() and any(peer.device_id == self._asker for peer in self.link.devices())
        )

    def _power(self, action: str, device_id: str) -> None:
        if action not in control.power_actions():
            raise ValidationError("Este computador não aceita esta ação.")
        self._asker = device_id
        if action not in WAITED:
            self._soon_action = action
            self._soon.start()  # The answer leaves before the computer stops.
            return
        self.cancel()
        self._waiting, self._until = action, time.monotonic() + WAIT_SECONDS
        self._timer.start(WAIT_SECONDS * 1000)
        devices = {peer.device_id: peer.name for peer in self.link.devices()} | {AGENT: "O agente"}
        name = devices.get(device_id, "outro aparelho")
        self.warned.emit(POWER[action][1], name)

    def agent_power(self, action: str) -> str:
        """Asked by the agent of this computer, after the person approved it."""
        self._power(action, AGENT)
        wait = f" em {WAIT_SECONDS} segundos" if action in WAITED else ""
        return f"O computador vai {POWER[action][1]}{wait}."

    def cancel(self) -> None:
        self._timer.stop()
        self._waiting = ""
        self.calmed.emit()

    def _finish(self) -> None:
        action = self._waiting
        self.cancel()
        if self._still_may():
            self._do(action)

    def _finish_soon(self) -> None:
        if self._still_may():
            self._do(self._soon_action)

    def _do(self, action: str) -> None:
        try:
            control.do_power(action)
        except (TaskfyError, OSError):
            logger.warning("A ação %s não foi aceita pelo sistema.", action, exc_info=True)

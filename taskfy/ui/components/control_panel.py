"""Controls another computer of the group from this one."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QSlider, QVBoxLayout, QWidget

from taskfy.ui.components.command_palette import CommandPalette
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    open_modal,
    row,
    run_busy,
    toast,
)
from taskfy.ui.control_remote import POWER, WAIT_SECONDS, WAITED
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import run_in_background

EVERY_MS = 2000


class VolumeSlider(QSlider):
    """Sends where it stopped, and not each step on the way."""

    chosen = Signal(int)

    def __init__(self, name: str):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(0, 100)
        self.setAccessibleName(name)
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(200)
        self._wait.timeout.connect(lambda: self.chosen.emit(self.value()))
        self.valueChanged.connect(lambda _value: self._wait.start())

    def show_value(self, value: int) -> None:
        if self.isSliderDown() or self._wait.isActive():
            return
        self.blockSignals(True)
        self.setValue(value)
        self.blockSignals(False)


class ControlPanel(QWidget):
    closed = Signal()

    def __init__(self, link, device, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedWidth(500)
        self.link, self.device = link, device
        self._asking = False
        self._power: list[str] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(10)
        root.addWidget(label(f"Controlar {device.name}", "DialogTitle"))
        self.status = label("Conectando...")
        root.addWidget(self.status)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        body.addWidget(label("Música do Taskfy", "SectionTitle"))
        self.track = ElidedLabel("", "")
        body.addWidget(self.track)
        self.music = [
            button("", lambda: self.act("music_previous"), "previous", tooltip="Música anterior"),
            button("", lambda: self.act("music_toggle"), "play", tooltip="Tocar ou pausar"),
            button("", lambda: self.act("music_next"), "next", tooltip="Próxima música"),
        ]
        self.music_volume = VolumeSlider("Volume da música do Taskfy")
        self.music_volume.chosen.connect(lambda value: self.act("music_volume", value))
        line = row(*self.music, self.music_volume)
        line.setStretch(3, 1)
        body.addLayout(line)

        body.addWidget(label("Som do computador", "SectionTitle"))
        self.volume = VolumeSlider("Volume do computador")
        self.volume.chosen.connect(lambda value: self.act("volume", value))
        self.mute = QCheckBox("Sem som")
        self.mute.clicked.connect(lambda on: self.act("mute", on))
        line = row(self.volume, self.mute)
        line.setStretch(0, 1)
        body.addLayout(line)
        self.keys = [
            button("", lambda: self.act("media_previous"), "previous", tooltip="Anterior em outros programas"),
            button("", lambda: self.act("media_toggle"), "play", tooltip="Tocar ou pausar em outros programas"),
            button("", lambda: self.act("media_next"), "next", tooltip="Próxima em outros programas"),
        ]
        body.addLayout(row(*self.keys, label("Navegador, Spotify e outros programas", wrap=False), 1))

        body.addWidget(label("Computador", "SectionTitle"))
        self.power = row()
        body.addLayout(self.power)
        self.waiting = label()
        self.stop = button("Cancelar", lambda: self.act("cancel"), "close")
        waiting = row(self.waiting, self.stop)
        waiting.setStretch(0, 1)
        body.addLayout(waiting)
        root.addWidget(self.body)
        self.body.setEnabled(False)
        self.programs = button("Abrir um programa", self.choose_program, "search")
        self.programs.setEnabled(False)
        root.addLayout(row(self.programs, 1, button("Fechar", self.closed.emit)))

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.ask)
        self.stop.hide()
        self.ask()

    def ask(self) -> None:
        if not self._asking:
            self._request(lambda: self.link.ask(self.device.device_id, "GET", "/controle"))

    def act(self, action: str, value: object = None) -> None:
        data = {"action": action, "value": value}
        self._request(lambda: self.link.ask(self.device.device_id, "POST", "/controle", data), told=True)

    def _request(self, work: Callable[[], dict], *, told: bool = False) -> None:
        self._asking = True
        self._timer.stop()

        def done(state: dict) -> None:
            self.show_state(state)
            again()

        def fail(error: str) -> None:
            if told:
                toast(self, error)
            else:
                self.status.setText(error)
                self.body.setEnabled(False)
                self.programs.setEnabled(False)
            again()

        def again() -> None:
            self._asking = False
            if self.isVisible():
                self._timer.start(EVERY_MS)

        run_in_background(self, work, done, fail)

    def show_state(self, state: dict) -> None:
        self.body.setEnabled(True)
        self.programs.setEnabled(state["keys"])
        parts = [f"Processador {state['cpu']}%", f"memória {state['memory']}%"]
        if battery := state["battery"]:
            parts.append(f"bateria {battery['percent']}%" + (", na tomada" if battery["charging"] else ""))
        self.status.setText(", ".join(parts) + ".")

        music = state["music"]
        self.track.setText(music["title"] or "Nenhuma música na fila deste computador")
        for item in self.music:
            item.setEnabled(music["available"])
        self.music[1].setIcon(icon("pause" if music["playing"] else "play"))
        self.music_volume.show_value(music["volume"])

        sound = state["sound"]
        for item in (self.volume, self.mute):
            item.setEnabled(sound is not None)
        if sound:
            self.volume.show_value(sound["volume"])
            self.mute.setChecked(sound["muted"])
        for item in self.keys:
            item.setEnabled(state["keys"])

        if state["power"] != self._power:
            self._power = state["power"]
            clear_layout(self.power)
            for action in self._power:
                if action in POWER:
                    self.power.addWidget(button(POWER[action][0], lambda a=action: self.ask_power(a)))
            self.power.addStretch(1)
        waiting = state["waiting"]
        self.stop.setVisible(bool(waiting))
        self.waiting.setText(f"Vai {POWER[waiting['action']][1]} em {waiting['seconds']} s." if waiting else "")

    def ask_power(self, action: str) -> None:
        if action == "lock":
            self.act(action)
            return
        name, verb = POWER[action]
        wait = f" Haverá {WAIT_SECONDS} segundos para cancelar." if action in WAITED else ""
        confirm(
            self,
            f"{name}?",
            f"{self.device.name} vai {verb}.{wait} Depois disso, só alguém perto dele consegue ligar de novo.",
            name,
            lambda: self.act(action),
        )

    def choose_program(self) -> None:
        def show(answer: dict) -> None:
            names = {item["id"]: item["name"] for item in answer["programs"]}
            if not names:
                toast(self, "Este computador não informou nenhum programa.")
                return
            palette = CommandPalette([(key, name, "play") for key, name in names.items()])
            palette.search.setPlaceholderText(f"Programa para abrir em {self.device.name}")
            overlay = open_modal(self, palette)
            palette.cancelled.connect(overlay.close)

            def choose(key: str) -> None:
                overlay.close()
                self.act("open", key)
                toast(self, f"Abrindo {names[key]} em {self.device.name}.")

            palette.command_requested.connect(choose)

        run_busy(
            self,
            "Lendo os programas...",
            lambda: self.link.ask(self.device.device_id, "GET", "/controle/programas"),
            show,
        )

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
from PySide6.QtWidgets import QComboBox, QMenu, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.time_utils import format_moment
from taskfy.integrations.system.loopback import RATE
from taskfy.ui.components.remote_view import RemoteView
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    page_layout,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.control_remote import ALLOWED
from taskfy.ui.screen_remote import CONTROL, WATCH, ScreenDoor
from taskfy.ui.screen_watch import ScreenWatch

LEVELS = (("", "Não pode"), (WATCH, "Só ver"), (CONTROL, "Ver e controlar"))
KINDS = (("even", "Imagem equilibrada"), ("fast", "Imagem mais rápida"), ("sharp", "Imagem mais nítida"))
SHORTCUTS = (
    ("Tecla Windows", "Win", ()),
    ("Trocar de janela (Alt+Tab)", "Tab", ("alt",)),
    ("Fechar a janela (Alt+F4)", "F4", ("alt",)),
    ("Mostrar a área de trabalho (Win+D)", "D", ("win",)),
    ("Gerenciador de Tarefas (Ctrl+Shift+Esc)", "Escape", ("ctrl", "shift")),
    ("Copiar a tela (Print Screen)", "PrintScreen", ()),
)
NOTES = {
    "locked": "O outro computador está bloqueado ou mostra um pedido de administrador. O Windows não deixa nenhum programa "
    "ver nem tocar nessa tela. Ela volta quando alguém responder lá.",
    "administrator": "A janela da frente foi aberta como administrador. O Windows ignora os cliques e as teclas daqui nela.",
    "failed": "O outro computador não conseguiu mostrar a tela. Encerre e tente de novo.",
}


class RemotePage(QWidget):
    """Use another computer, see the phone, and choose who may use the screen of this one."""

    wide_changed = Signal(bool)
    navigate_requested = Signal(str)

    def __init__(self, services, door: ScreenDoor, parent=None):
        super().__init__(parent)
        self.link, self.settings, self.door = services.link, services.settings_service, door
        self.watch: ScreenWatch | None = None
        self.phone = ""  # The one on the screen.
        self.wide = False
        self._phones: dict[str, tuple[str, QImage]] = {}
        self._sink: QAudioSink | None = None
        self._speaker = None
        self._full: QWidget | None = None
        self._name = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.parts = QStackedWidget()
        outer.addWidget(self.parts)
        self.home = QWidget()
        root = page_layout(self.home, "Tela remota")
        scroll, self.list = scroll_column()
        self.list.setSpacing(12)
        root.addWidget(scroll, 1)
        self.parts.addWidget(self.home)
        self.parts.addWidget(self._build_viewer())
        door.changed.connect(lambda: self.isVisible() and self._draw())
        door.phone_showed.connect(self._phone_showed)

    # The list

    def refresh(self) -> None:
        self._draw()

    @refills(lambda self: self.list)
    def _draw(self) -> None:
        clear_layout(self.list)
        self.levels: dict[str, QComboBox] = {}
        devices = self.link.devices()
        self.list.addWidget(self._computers([one for one in devices if one.port]))
        self.list.addWidget(self._phone_card())
        self.list.addWidget(self._permissions(devices))
        self.list.addWidget(
            card(
                "O que não dá para fazer",
                label(
                    "O Windows esconde de qualquer programa a tela de bloqueio e os pedidos de administrador, então eles não "
                    "aparecem do outro lado. Janelas abertas como administrador aparecem, mas não aceitam cliques nem teclas "
                    "de fora. Filmes protegidos ficam pretos. O computador precisa estar ligado, com o Taskfy aberto ou em "
                    "segundo plano."
                ),
            )[0]
        )
        self.list.addStretch(1)

    def _line(self, name: str, detail: str, *ends: QWidget):
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(name, "TaskTitle"))
        texts.addWidget(label(detail, wrap=False))
        line = row(texts, *ends)
        line.setStretch(0, 1)
        return line

    def _computers(self, computers: list) -> QWidget:
        frame, layout = card("Usar outro computador")
        if not computers:
            layout.addWidget(label("Conecte outro computador em Aparelhos para ver e usar a tela dele aqui."))
            layout.addLayout(row(button("Abrir Aparelhos", lambda: self.navigate_requested.emit("devices"), "devices"), 1))
            return frame
        layout.addWidget(label("O outro computador precisa ter liberado este aqui, na página Tela remota dele."))
        for one in computers:
            online = self.link.online(one.device_id)
            seen = format_moment(one.last_seen, fallback="nunca")
            state = "Conectado agora" if online else f"Visto por último: {seen}"
            start = button("Ver a tela", lambda d=one: self.start(d.device_id, d.name), "devices", primary=online)
            start.setAccessibleName(f"Ver a tela de {one.name}")
            layout.addLayout(self._line(one.name, state, start))
        return frame

    def _phone_card(self) -> QWidget:
        frame, layout = card("Ver a tela do celular")
        for device_id, (name, _image) in self._phones.items():
            layout.addLayout(
                self._line(name, "Mostrando a tela agora", button("Ver", lambda d=device_id: self.show_phone(d), "phone", primary=True))
            )
        layout.addWidget(
            label(
                "No aplicativo do celular, abra Mais, Controlar e toque em Mostrar este celular. O Android pergunta toda vez, e a "
                "transmissão só começa por lá. Dá para ver, mas não para tocar: isso exigiria uma permissão que faz o Android "
                "recusar a instalação."
            )
        )
        return frame

    def _permissions(self, devices: list) -> QWidget:
        frame, layout = card(
            "Quem pode usar a tela deste computador",
            label(
                "Ninguém pode até você escolher aqui. Enquanto alguém estiver vendo, um aviso fica por cima das janelas, com o "
                "botão Encerrar. A assistente não tem acesso a isto."
            ),
        )
        last = self.door.last()
        for one in devices:
            choice = QComboBox()
            choice.setAccessibleName(f"O que {one.name} pode fazer com a tela deste computador")
            for key, text in LEVELS:
                choice.addItem(text, key)
            choice.setCurrentIndex(choice.findData(self.door.level(one.device_id)))
            choice.activated.connect(lambda _index, d=one, c=choice: self._choose(d, c))
            self.levels[one.device_id] = choice
            used = _moment(last.get(one.device_id))
            layout.addLayout(self._line(one.name, f"Último acesso: {used}" if used else "Nunca usou a tela", choice))
        if not devices:
            layout.addWidget(label("Nenhum aparelho conectado ainda."))
        if any(self.door.level(one.device_id) for one in devices) and not self.settings.get_bool(ALLOWED):
            layout.addWidget(label("O controle deste computador está desligado em Aparelhos, então ninguém entra agora.", "InlineNotice"))
        if session := self.door.session:
            name = self.door.name_of(session.device_id)
            layout.addLayout(self._line(f"{name} está aqui agora", "", button("Encerrar", self.door.stop, "stop", danger=True)))
        return frame

    def _choose(self, device, choice: QComboBox) -> None:
        wanted, now = choice.currentData(), self.door.level(device.device_id)
        if wanted == now:
            return
        if not wanted or (now == CONTROL and wanted == WATCH):
            self.door.allow(device.device_id, wanted)
            return
        choice.setCurrentIndex(choice.findData(now))  # Until it is confirmed.
        does = "verá tudo o que estiver aberto neste computador, como mensagens e senhas à mostra"
        if wanted == CONTROL:
            does += ", e poderá usar o mouse e o teclado como se estivesse na frente dele"
        first = "" if self.settings.get_bool(ALLOWED) else " Isto também liga o controle deste computador pelos seus aparelhos."

        def allow() -> None:
            self.settings.set_bool(ALLOWED, True)
            self.door.allow(device.device_id, wanted)

        confirm(self, f"Liberar a tela para {device.name}?", f"Quem estiver com esse aparelho {does}.{first}", "Liberar", allow)

    # The screen of the other device

    def _build_viewer(self) -> QWidget:
        self.viewer = QWidget()
        layout = QVBoxLayout(self.viewer)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        self.leave_button = button("Encerrar", self.leave, "close", danger=True, tooltip="Encerra o acesso (Ctrl+Alt+Q)")
        self.leave_button.setAccessibleName("Encerrar")
        self.title = ElidedLabel("", "TaskTitle")
        self.screens = QComboBox()
        self.screens.setAccessibleName("Tela do outro computador")
        self.screens.activated.connect(self._pick_screen)
        self.kinds = QComboBox()
        self.kinds.setAccessibleName("Qualidade da imagem")
        for key, text in KINDS:
            self.kinds.addItem(text, key)
        self.kinds.activated.connect(self._pick_kind)
        self.sound = button("Som", self._toggle_sound, "headphones", tooltip="Ouvir aqui o som do outro computador")
        self.sound.setCheckable(True)
        self.keys = button("Mais", self._open_keys, "more", tooltip="Levar e trazer texto copiado, e teclas de atalho")
        self.full = button("Tela cheia", self.toggle_full, "image", tooltip="Entra e sai da tela cheia (F11)")
        bar = row(self.leave_button, self.title, self.screens, self.kinds, self.sound, self.keys, self.full)
        bar.setStretch(1, 1)
        layout.addLayout(bar)
        self.note = label("", "InlineNotice")
        self.note.hide()
        layout.addWidget(self.note)
        self.view = RemoteView()
        self.view.touched.connect(lambda event: self.watch and self.watch.touch(event))
        self.view.leave_asked.connect(self.leave)
        self.view.full_asked.connect(self.toggle_full)
        layout.addWidget(self.view, 1)
        QShortcut(QKeySequence("F11"), self.viewer, self.toggle_full, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        return self.viewer

    def _begin(self, name: str) -> None:
        self._name = name
        self.title.setText(name)
        self.view.show_image(QImage())
        self.view.allow(False)
        self.note.setText(f"Abrindo a tela de {name}...")
        self.note.show()
        self.sound.setChecked(False)
        for part in (self.screens, self.kinds, self.sound, self.keys):
            part.hide()
        self.parts.setCurrentIndex(1)
        self._set_wide(True)

    def start(self, device_id: str, name: str) -> None:
        self.leave()
        self._begin(name)
        watch = self.watch = ScreenWatch(self.link, device_id, self)
        watch.kind = self.kinds.currentData()
        watch.opened.connect(self._opened)
        watch.image.connect(self._image)
        watch.sound.connect(self._play)
        watch.told.connect(lambda text: toast(self, text))
        watch.copied.connect(self._copied)
        watch.ended.connect(self._ended)

    def _opened(self, answer: dict) -> None:
        if self.sender() is not self.watch:
            return
        self.view.allow(bool(answer["control"]))
        self.kinds.show()
        self.sound.show()
        self.keys.setVisible(self.view.controls)
        self.title.setText(self._name if self.view.controls else f"{self._name} (só ver)")
        self.view.setFocus()

    def _image(self, image: QImage, header: dict) -> None:
        if self.sender() is not self.watch:
            return
        self.view.show_image(image, header["cursor"])
        count = len(header["screens"])
        if self.screens.count() != count:
            self.screens.clear()
            for index in range(count):
                self.screens.addItem(f"Tela {index + 1}", index)
            self.screens.setCurrentIndex(header["screen"])
        self.screens.setVisible(count > 1)
        text = NOTES.get(header["note"], "")
        if text != self.note.text():
            self.note.setText(text)
        self.note.setVisible(bool(text))

    def _ended(self, reason: str) -> None:
        if self.sender() is self.watch:
            self.leave()
            toast(self, reason)

    def leave(self) -> None:
        if self._full:
            self.toggle_full()
        if self.watch:
            self.watch.stop()
            self.watch.deleteLater()
            self.watch = None
        if self.phone:
            phone, self.phone = self.phone, ""
            self.door.stop_phone(phone)
        self._stop_sound()
        self.view.show_image(QImage())
        if self.parts.currentIndex():
            self.parts.setCurrentIndex(0)
            self._set_wide(False)
            self._draw()

    def _set_wide(self, wide: bool) -> None:
        if wide != self.wide:
            self.wide = wide
            self.wide_changed.emit(wide)

    def toggle_full(self) -> None:
        if self._full:
            full, self._full = self._full, None
            self.parts.insertWidget(1, self.viewer)
            self.parts.setCurrentIndex(1)
            full.close()
            full.deleteLater()
        elif self.parts.currentIndex():
            full = self._full = _FullWindow()
            full.setStyleSheet(self.styleSheet())
            full.setWindowTitle(f"Tela de {self._name}")
            full.closed.connect(lambda: self._full is full and self.toggle_full())
            place = QVBoxLayout(full)
            place.setContentsMargins(0, 0, 0, 0)
            place.addWidget(self.viewer)
            self.viewer.show()
            full.setScreen(self.screen())
            full.showFullScreen()
        self.full.setText("Sair da tela cheia" if self._full else "Tela cheia")
        self.view.setFocus()

    def _pick_screen(self) -> None:
        if self.watch:
            self.watch.screen = self.screens.currentData() or 0
        self.view.setFocus()

    def _pick_kind(self) -> None:
        if self.watch:
            self.watch.kind = self.kinds.currentData()
        self.view.setFocus()

    def _open_keys(self) -> None:
        menu = QMenu(self)
        menu.addAction("Levar o texto copiado aqui", self._paste)
        menu.addAction("Trazer o texto copiado lá", self._fetch)
        menu.addSeparator()
        for text, key, extra in SHORTCUTS:
            menu.addAction(text, lambda k=key, e=extra: self._press(k, e))
        menu.exec(self.keys.mapToGlobal(self.keys.rect().bottomLeft()))
        self.view.setFocus()

    def _press(self, key: str, extra: tuple) -> None:
        if self.watch:
            self.watch.touch({"do": "key", "key": key, "with": list(extra)})

    def _paste(self) -> None:
        text = QGuiApplication.clipboard().text()
        if not text:
            toast(self, "Não há texto copiado neste computador.")
        elif self.watch:
            self.watch.paste(text)
        self.view.setFocus()

    def _fetch(self) -> None:
        if self.watch:
            self.watch.fetch()
        self.view.setFocus()

    def _copied(self, text: str) -> None:
        if text == "\0":
            toast(self, "O texto está pronto para colar no outro computador.")
        elif text:
            QGuiApplication.clipboard().setText(text)
            toast(self, "O texto copiado lá está pronto para colar aqui.")
        else:
            toast(self, "Não há texto copiado no outro computador.")

    # The sound

    def _toggle_sound(self) -> None:
        if self.watch:
            self.watch.hear(self.sound.isChecked())
        if not self.sound.isChecked():
            self._stop_sound()
        self.view.setFocus()

    def _play(self, data: bytes) -> None:
        if self.sender() is not self.watch or not self.sound.isChecked():
            return
        if self._sink is None:
            kind = QAudioFormat()
            kind.setSampleRate(RATE)
            kind.setChannelCount(2)
            kind.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), kind, self)
            self._sink.setBufferSize(RATE * 4 // 2)
            self._speaker = self._sink.start()
        if self._speaker is None or self._sink.error() not in (QAudio.Error.NoError, QAudio.Error.UnderrunError):
            self._stop_sound()
            return
        # What does not fit would only arrive later and later.
        self._speaker.write(data[: self._sink.bytesFree() // 4 * 4])

    def _stop_sound(self) -> None:
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
        self._sink = self._speaker = None

    # The phone

    def _phone_showed(self, device_id: str, name: str, image: QImage) -> None:
        new = device_id not in self._phones
        if image.isNull():
            self._phones.pop(device_id, None)
            if self.phone == device_id:
                self.phone = ""
                self.leave()
                toast(self, f"{name} parou de mostrar a tela.")
            elif self.isVisible():
                self._draw()
            return
        self._phones[device_id] = (name, image)
        if self.phone == device_id:
            self.view.show_image(image)
        elif new and self.isVisible() and not self.parts.currentIndex():
            self._draw()

    def hold_phone(self, device_id: str, name: str, image: QImage) -> None:
        """The image that made the window build this page."""
        self._phones.setdefault(device_id, (name, image))

    def show_phone(self, device_id: str) -> None:
        if device_id not in self._phones:
            return
        self.leave()
        name, image = self._phones[device_id]
        self._begin(name)
        self.phone = device_id
        self.note.hide()
        self.view.show_image(image)
        self.view.setFocus()


class _FullWindow(QWidget):
    closed = Signal()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.closed.emit()
        super().closeEvent(event)


def _moment(text: object) -> str:
    try:
        datetime.fromisoformat(str(text))
    except ValueError:
        return ""
    return format_moment(str(text))

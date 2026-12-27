from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QImage, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.private_text import is_private
from taskfy.core.time_utils import format_moment
from taskfy.integrations.system import full_access
from taskfy.integrations.system.loopback import RATE
from taskfy.link.signing import number_of
from taskfy.ui.components.control_panel import ControlPanel
from taskfy.ui.components.remote_view import RemoteView
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    open_modal,
    page_layout,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.control_remote import ALLOWED, SCREEN
from taskfy.ui.image_utils import read_image
from taskfy.ui.phone_door import OURS as PHONE_MARK
from taskfy.ui.phone_door import is_secret, pack
from taskfy.ui.screen_remote import (
    ASK,
    CONTROL,
    MOST_CLIPBOARD,
    MOST_FILES,
    OURS,
    WATCH,
    ScreenDoor,
)
from taskfy.ui.screen_watch import ScreenWatch
from taskfy.ui.utils.file_picker import pick_any_files
from taskfy.ui.utils.worker import run_in_background

LEVELS = (("", "Não pode"), (WATCH, "Só ver"), (CONTROL, "Ver e controlar"))
SHARE = "remote.share"  # What is copied in one is pasted in the other, while the person uses it.
KIND = "remote.kind"
KINDS = (("auto", "Qualidade automática"), ("even", "Imagem equilibrada"), ("fast", "Imagem mais rápida"), ("sharp", "Imagem mais nítida"))
SHORTCUTS = (
    ("Tecla Windows", "Win", ()),
    ("Trocar de janela (Alt+Tab)", "Tab", ("alt",)),
    ("Fechar a janela (Alt+F4)", "F4", ("alt",)),
    ("Mostrar a área de trabalho (Win+D)", "D", ("win",)),
    ("Gerenciador de Tarefas (Ctrl+Shift+Esc)", "Escape", ("ctrl", "shift")),
    ("Copiar a tela (Print Screen)", "PrintScreen", ()),
)
ENDED_STEPS = {
    403: "No outro computador, abra o Taskfy e entre em Tela remota.\n"
    "Em Quem pode usar a tela deste computador, escolha Ver e controlar para este aqui. Assim ele também entra quando não "
    "houver ninguém lá.\n"
    "Volte aqui e clique em Conectar de novo.",
    503: "Confira se o outro computador está ligado e com o Taskfy aberto, ou em segundo plano.\n"
    "Veja se a conexão está ligada na página Aparelhos dos dois.\n"
    "Na mesma rede ele aparece sozinho. De outro lugar, os dois precisam do Tailscale ligado.",
}
NOTES = {
    "locked": "O outro computador está bloqueado ou mostra um pedido de administrador. O Windows não deixa nenhum programa "
    "ver nem tocar nessa tela. Ela volta quando alguém responder lá. Para entrar também nessas telas, ligue o Acesso completo "
    "na página Tela remota de lá.",
    "administrator": "A janela da frente foi aberta como administrador. O Windows ignora os cliques e as teclas daqui nela. "
    "O Acesso completo, na página Tela remota de lá, resolve isso.",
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
        self.wide = self.shows_other_screen = False
        self._phones: dict[str, tuple[str, QImage]] = {}
        self._sink: QAudioSink | None = None
        self._speaker = None
        self._full: QWidget | None = None
        self._name = self._device_id = ""
        self._can: list[str] = []
        self._copied, self._offered = 0, -1  # What is copied here counts up, so that it goes only once.
        self._sent_files = -1
        QGuiApplication.clipboard().dataChanged.connect(self._copied_here)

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
        self.parts.addWidget(self._build_ended())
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
        self.list.addWidget(self._full_card(devices))
        self.list.addWidget(
            card(
                "O que não dá para fazer",
                label(
                    "Sem o Acesso completo, a tela de bloqueio e os pedidos de administrador não aparecem do outro lado, e as "
                    "janelas de administrador não aceitam cliques nem teclas de fora. Filmes protegidos ficam pretos. O "
                    "computador precisa estar ligado, com o Taskfy aberto ou em segundo plano. Depois de reiniciar, alguém "
                    "precisa entrar no Windows uma vez, porque antes disso o Taskfy ainda não abriu."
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
        frame, layout = card("Conectar a outro computador")
        if not computers:
            layout.addWidget(label("Conecte outro computador em Aparelhos para ver e usar a tela dele aqui."))
            layout.addLayout(row(button("Abrir Aparelhos", lambda: self.navigate_requested.emit("devices"), "devices"), 1))
            return frame
        layout.addWidget(
            label(
                "Clique em Conectar para ver a tela dele aqui e usar com o seu mouse e o seu teclado. Se ele ainda não liberou "
                "este computador, aparece um pedido lá para alguém aceitar."
            )
        )
        for one in computers:
            online = self.link.online(one.device_id)
            seen = format_moment(one.last_seen, fallback="nunca")
            state = "Conectado agora" if online else f"Visto por último: {seen}"
            start = button("Conectar", lambda d=one: self.start(d.device_id, d.name), "tv", primary=True)
            start.setAccessibleName(f"Conectar a {one.name}")
            panel = button("Som e programas", lambda d=one: self._open_panel(d), "settings")
            panel.setAccessibleName(f"Som, programas e energia de {one.name}")
            layout.addLayout(self._line(one.name, state, panel, start))
        return frame

    def _open_panel(self, device) -> None:
        panel = ControlPanel(self.link, device)
        panel.closed.connect(open_modal(self, panel).close)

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
                "Ninguém entra sem você escolher aqui ou aceitar o pedido na hora. Enquanto alguém estiver vendo, um aviso fica "
                "por cima das janelas, com o botão Encerrar. A assistente não tem acesso a isto."
            ),
        )
        ask = QCheckBox("Deixar meus aparelhos pedirem para entrar. Eu aceito ou recuso na hora")
        ask.setChecked(self.door.may_ask())
        ask.clicked.connect(lambda on: self.settings.set_bool(ASK, on))
        layout.addWidget(ask)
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
            layout.addWidget(label("O controle deste computador está desligado em Aparelhos, então só entra quem você aceitar na hora.", "InlineNotice"))
        if session := self.door.session:
            name = self.door.name_of(session.device_id)
            layout.addLayout(self._line(f"{name} está aqui agora", "", button("Encerrar", self.door.stop, "stop", danger=True)))
        return frame

    # The full access

    def _full_card(self, devices: list) -> QWidget:
        now = full_access.state()
        frame, layout = card(
            "Acesso completo",
            label(
                "Deixa um aparelho ver e responder aos pedidos de administrador, usar as janelas de administrador e desbloquear "
                "a tela com a sua senha. Vem desligado. O Windows pede a sua autorização uma vez, aqui neste computador."
            ),
        )
        if not full_access.program():
            layout.addWidget(label("Esta cópia do Taskfy não trouxe o programa do acesso completo.", "InlineNotice"))
        elif now.installed and not now.mine:
            layout.addWidget(label("Outra pessoa deste computador usa o acesso completo. Ligar aqui o tira dela.", "InlineNotice"))
        may = [one for one in devices if self.door.level(one.device_id) == CONTROL]
        for one in may:
            key = self.door.full_key(one.device_id)
            on = bool(key) and now.keys.get(one.device_id) == key
            if on and now.current:
                end = button("Desligar", lambda d=one: self._full_off(d), "stop", danger=True)
                detail = "Ligado"
            else:
                end = button("Atualizar" if on else "Ligar", lambda d=one, k=key: self._full_on(d, k), "shield", primary=True)
                end.setEnabled(bool(key) and full_access.program() is not None)
                detail = "Desligado" if key else "Antes, abra a tela deste computador nesse aparelho uma vez"
                if on:
                    detail = "Ligado, em uma versão antiga"
            end.setAccessibleName(f"{end.text()} o acesso completo de {one.name}")
            layout.addLayout(self._line(one.name, detail, end))
        if not may:
            layout.addWidget(label("Para ligar, escolha Ver e controlar para um aparelho, logo acima."))
        if now.installed:
            layout.addLayout(row(button("Remover do Windows", self._full_remove, "delete"), 1))
        return frame

    def _full_on(self, device, key: str) -> None:
        confirm(
            self,
            f"Ligar o acesso completo para {device.name}?",
            "O Windows vai pedir a sua autorização para o programa TaskfyAcesso, que aparece sem fornecedor conhecido porque o "
            "Taskfy não tem uma assinatura paga.\n\n"
            f"Depois aparece uma pergunta com um número. No aparelho {device.name}, abra a tela deste computador e toque em Mais: "
            "o número precisa ser igual.\n\n"
            "Quem estiver com esse aparelho desbloqueado poderá mudar qualquer coisa neste computador.",
            "Continuar",
            lambda: self._full_run(lambda: full_access.turn_on(device.device_id, device.name, key), "O acesso completo está ligado."),
        )

    def _full_off(self, device) -> None:
        def work() -> bool:
            if not self.door.forget_full(device.device_id):
                raise TaskfyError("O acesso completo não respondeu. Use Remover do Windows.")
            return True

        self._full_run(work, "O acesso completo desse aparelho está desligado.")

    def _full_remove(self) -> None:
        confirm(
            self, "Remover o acesso completo?", "Nenhum aparelho terá mais acesso completo. A tela remota comum continua igual.",
            "Remover", lambda: self._full_run(full_access.turn_off, "O acesso completo foi removido do Windows."),
        )  # fmt: skip

    def _full_run(self, work, done: str) -> None:
        def ended(changed: bool) -> None:
            if changed:
                toast(self, done)
            self._draw()

        def failed(error: str) -> None:
            toast(self, error)
            self._draw()

        run_in_background(self, work, ended, failed)

    def _choose(self, device, choice: QComboBox) -> None:
        wanted, now = choice.currentData(), self.door.level(device.device_id)
        if wanted == now:
            return
        if not wanted or (now == CONTROL and wanted == WATCH):
            self.door.allow(device.device_id, wanted)
            return
        choice.setCurrentIndex(choice.findData(now))  # Until it is confirmed.
        does = "verá tudo o que estiver aberto neste computador, como mensagens e senhas à mostra, e poderá ouvir o som dele"
        if wanted == CONTROL:
            does += ", e poderá usar o mouse, o teclado e o que for copiado, como se estivesse na frente dele"
        first = "" if self.settings.get_bool(ALLOWED) else (
            " Isto também liga o controle deste computador: todos os seus aparelhos poderão mudar o som, abrir programas e "
            "desligar. Dá para desligar em Aparelhos."
        )

        def allow() -> None:
            if not self.settings.get_bool(ALLOWED):
                self.settings.set_bool(SCREEN, False)
            self.settings.set_bool(ALLOWED, True)
            self.door.allow(device.device_id, wanted)

        confirm(self, f"Liberar a tela para {device.name}?", f"Quem estiver com esse aparelho {does}.{first}", "Liberar", allow)

    # The screen of the other device

    def _build_viewer(self) -> QWidget:
        self.viewer = QWidget()
        layout = self._place = QVBoxLayout(self.viewer)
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
        self.keys = button("Mais", self._open_keys, "more", tooltip="Arquivos, copiar e colar, tamanho e teclas de atalho")
        self.full = button("Tela cheia", self.toggle_full, "image", tooltip="Entra e sai da tela cheia (F11)")
        line = row(self.leave_button, self.title, self.screens, self.kinds, self.sound, self.keys, self.full)
        line.setStretch(1, 1)
        self.bar = QFrame()
        self.bar.setLayout(line)
        line.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.bar)
        self._bar_away = QTimer(self)
        self._bar_away.setSingleShot(True)
        self._bar_away.setInterval(2500)
        self._bar_away.timeout.connect(self._hide_bar)
        self.note = label("", "InlineNotice")
        self.note.hide()
        layout.addWidget(self.note)
        self.view = RemoteView()
        self.view.touched.connect(lambda event: self.watch and self.watch.touch(event))
        self.view.leave_asked.connect(self.leave)
        self.view.full_asked.connect(self.toggle_full)
        self.view.focused.connect(self._offer)
        self.view.pointed.connect(self._pointed)
        self.view.dropped.connect(self._send_files)
        self.view.pasting = self._send_copied_files
        layout.addWidget(self.view, 1)
        self.tip = _Tip(self.viewer)
        self.viewer.installEventFilter(self.tip)
        QShortcut(QKeySequence("F11"), self.viewer, self.toggle_full, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        return self.viewer

    def _build_ended(self) -> QWidget:
        """Why it did not open or stopped, and what to do in the other computer."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        self.reason = label("", "")
        self.steps = label()
        self.again = button("Conectar de novo", lambda: self.start(self._device_id, self._name), "restore", primary=True)
        frame, _layout = card("Sem conexão", self.reason, self.steps, row(self.again, button("Voltar", self._go_home, "left"), 1))
        frame.setMaximumWidth(720)
        outer.addStretch(1)
        outer.addWidget(frame)
        outer.setAlignment(frame, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(2)
        frame.setMinimumWidth(480)
        return page

    def _go_home(self) -> None:
        self.parts.setCurrentIndex(0)
        self._draw()

    def _begin(self, name: str) -> None:
        self._name = name
        self.title.setText(name)
        self.view.show_image(QImage())
        self.view.allow(False)
        self.view.show_real(None)
        self.view.typist.direct = False
        self.tip.hide()
        self.note.setText(f"Conectando a {name}...")
        self.note.show()
        self.sound.setChecked(False)
        for part in (self.screens, self.kinds, self.sound, self.keys):
            part.hide()
        self.parts.setCurrentIndex(1)
        self._set_wide(True)

    def start(self, device_id: str, name: str) -> None:
        self.leave()
        self._begin(name)
        self._device_id, self._offered, self._sent_files = device_id, -1, -1
        watch = self.watch = ScreenWatch(self.link, device_id, self)
        self.kinds.setCurrentIndex(max(0, self.kinds.findData(self.settings.get(KIND) or "auto")))
        watch.kind = self.kinds.currentData()
        watch.shares = self._shares()
        watch.asking.connect(self._asking)
        watch.lost.connect(self._lost)
        watch.opened.connect(self._opened)
        watch.image.connect(self._image)
        watch.sound.connect(self._play)
        watch.told.connect(self.tip.say)
        watch.copied.connect(self._take_copied)
        watch.placed.connect(self._placed)
        watch.moving.connect(self.tip.keep)
        watch.fetched.connect(self._fetched)
        watch.ended.connect(self._ended)

    def _asking(self) -> None:
        if self.sender() is self.watch:
            self.note.setText(
                f"Um pedido apareceu na tela de {self._name}. Aceite lá para entrar. Para não precisar de ninguém da próxima "
                "vez, marque Deixar sempre no pedido."
            )
            self.note.show()

    def _lost(self) -> None:
        if self.sender() is self.watch:
            self.view.allow(False)
            self.note.setText(f"A conexão com {self._name} caiu. Tentando voltar sozinho. A imagem abaixo é a última que chegou.")
            self.note.show()

    def _opened(self, answer: dict) -> None:
        if self.sender() is not self.watch:
            return
        self._can = list(answer.get("can") or [])
        self.view.allow(bool(answer["control"]), "hold" in self._can)
        self.kinds.show()
        self.sound.show()
        self.keys.show()
        self.title.setText(self._name if self.view.controls else f"{self._name} (só ver)")
        self.view.setFocus()
        self._offer()

    def _image(self, image: QImage, header: dict) -> None:
        if self.sender() is not self.watch:
            return
        self.view.show_image(image, header["cursor"])
        if self.view.controls:
            self.view.point_as(str(header.get("pointer") or "arrow"))
        if self.view.real and header["screens"]:
            place = header["screens"][header["screen"]]
            self.view.show_real((place["width"], place["height"]))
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

    def _ended(self, reason: str, status: int) -> None:
        if self.sender() is not self.watch:
            return
        self.leave()
        self.reason.setText(reason)
        steps = ENDED_STEPS.get(status, "")
        self.steps.setText(steps)
        self.steps.setVisible(bool(steps))
        self.parts.setCurrentIndex(2)
        self.again.setFocus()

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
        self.view.allow(False)
        self.view.show_image(QImage())
        if self.parts.currentIndex():
            self.parts.setCurrentIndex(0)
            self._set_wide(False)
            self._draw()

    def _set_wide(self, wide: bool) -> None:
        if wide != self.wide:
            self.wide = self.shows_other_screen = wide
            self.wide_changed.emit(wide)

    def toggle_full(self) -> None:
        self._bar_away.stop()
        if self._full:
            full, self._full = self._full, None
            self._place.insertWidget(0, self.bar)
            self._place.setContentsMargins(12, 10, 12, 12)
            self.bar.setObjectName("")
            self.bar.layout().setContentsMargins(0, 0, 0, 0)
            self.bar.show()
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
            # The image takes everything, and the bar comes back when the mouse goes to the top.
            self._place.removeWidget(self.bar)
            self._place.setContentsMargins(0, 0, 0, 0)
            self.bar.setObjectName("Card")
            self.bar.layout().setContentsMargins(12, 8, 12, 8)
            self._show_bar()
            QTimer.singleShot(150, self.viewer, lambda: self._full and self._show_bar())  # Now the window has its size.
            self._bar_away.start()
            self.tip.say("Leve o mouse ao alto da tela para ver os botões. F11 sai da tela cheia.")
        self.bar.style().polish(self.bar)
        self.full.setText("Sair da tela cheia" if self._full else "Tela cheia")
        self.view.setFocus()

    def _show_bar(self) -> None:
        width = min(self.viewer.width(), 980)
        self.bar.setGeometry((self.viewer.width() - width) // 2, 0, width, self.bar.sizeHint().height())
        self.bar.show()
        self.bar.raise_()

    def _hide_bar(self) -> None:
        if self._full:
            self.bar.hide()

    def _pointed(self, spot) -> None:
        if not self._full:
            return
        if spot.y() <= 2:
            self._bar_away.stop()
            self._show_bar()
        elif self.bar.isVisible() and spot.y() > self.bar.height() + 24 and not self._bar_away.isActive():
            self._bar_away.start(400)

    def _pick_screen(self) -> None:
        if self.watch:
            self.watch.screen = self.screens.currentData() or 0
        self.view.setFocus()

    def _pick_kind(self) -> None:
        if self.watch:
            self.watch.kind = self.kinds.currentData()
            self.settings.set(KIND, self.watch.kind)
        self.view.setFocus()

    def _open_keys(self) -> None:
        self.build_menu().exec(self.keys.mapToGlobal(self.keys.rect().bottomLeft()))
        self.view.setFocus()

    def build_menu(self) -> QMenu:
        menu = QMenu(self.viewer)
        own = menu.addAction("Mostrar no tamanho original", self._toggle_real)
        own.setCheckable(True)
        own.setChecked(self.view.real is not None)
        if not self.view.controls:
            return menu
        menu.addSeparator()
        share = menu.addAction("Copiar em um e colar no outro", self._toggle_share)
        share.setCheckable(True)
        share.setChecked(self._shares())
        menu.addAction("Levar o que copiei aqui", self._paste)
        menu.addAction("Trazer o que foi copiado lá", self._fetch)
        if "files" in self._can:
            menu.addAction("Enviar arquivos...", self._pick_files)
        menu.addSeparator()
        if self.view.holds:
            direct = menu.addAction("Teclado para jogos", self._toggle_direct)
            direct.setCheckable(True)
            direct.setChecked(self.view.typist.direct)
        for text, key, extra in SHORTCUTS:
            menu.addAction(text, lambda k=key, e=extra: self._press(k, e))
        if self.watch and self.watch.point:
            menu.addSeparator()
            menu.addAction(f"Número para o acesso completo: {number_of(self.watch.point)}").setEnabled(False)
        return menu

    def _press(self, key: str, extra: tuple) -> None:
        if self.watch:
            self.watch.touch({"do": "key", "key": key, "with": list(extra)})

    def _toggle_real(self) -> None:
        image = self.view._image
        # The next image brings the right size.
        self.view.show_real(None if self.view.real else (max(1, image.width()), max(1, image.height())))

    def _toggle_direct(self) -> None:
        self.view.typist.direct = not self.view.typist.direct
        if self.view.typist.direct:
            self.tip.say("As teclas vão como em um jogo. Acentos podem não sair até você desligar.")

    # Copy here and paste there

    def _shares(self) -> bool:
        return self.settings.get_bool(SHARE, True)

    def _toggle_share(self) -> None:
        self.settings.set_bool(SHARE, not self._shares())
        if self.watch:
            self.watch.shares = self._shares()

    def _copied_here(self) -> None:
        self._copied += 1
        if self.watch and self.view.hasFocus():
            self._offer()

    def _offer(self) -> None:
        """What was copied here goes when the person comes to the other computer. What seems a password does not."""
        if not self.watch or not self.view.controls or not self._shares() or self._offered == self._copied:
            return
        self._offered = self._copied
        mime = QGuiApplication.clipboard().mimeData()
        if not mime or mime.hasFormat(OURS) or is_secret(mime) or (mime.hasText() and is_private(mime.text())):
            return
        if content := self._read_here(mime):
            self.watch.paste(content, auto=True)

    def _read_here(self, mime: QMimeData) -> dict | None:
        if mime.hasUrls():
            return None  # Files go when the person pastes them.
        if mime.text().strip():
            return {"text": mime.text()} if len(mime.text()) <= MOST_CLIPBOARD else None
        if mime.hasImage() and "copy" in self._can:
            image = QGuiApplication.clipboard().image()
            if not image.isNull():
                return {"image": base64.b64encode(pack(image)[0]).decode()}
        return None

    def _files_here(self) -> list[Path]:
        mime = QGuiApplication.clipboard().mimeData()
        if not mime or mime.hasFormat(OURS):
            return []
        return [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]

    def _paste(self) -> None:
        if files := self._files_here():
            self._send_files(files)
        elif not (content := self._read_here(QGuiApplication.clipboard().mimeData())):
            self.tip.say("Não há nada copiado neste computador que dê para levar.")
        elif self.watch:
            self.watch.paste(content)

    def _fetch(self) -> None:
        if self.watch:
            self.watch.fetch()

    def _placed(self, kind: str) -> None:
        what = {"files": "Os arquivos chegaram. Cole", "image": "A imagem está pronta. Cole"}.get(kind, "O texto está pronto. Cole")
        self.tip.say(f"{what} no outro computador com Ctrl+V.")

    def _take_copied(self, content: dict) -> None:
        if self.sender() is not self.watch:
            return
        files, auto = content.get("files"), content.get("auto")
        mime = QMimeData()
        mime.setData(OURS, b"1")
        # It came from another computer, which may have held it as a secret, so it does not go on to the phones.
        mime.setData(PHONE_MARK, b"1")
        if files is not None:
            if not files:
                self.tip.say("Só dá para trazer arquivos. Compacte a pasta no outro computador primeiro.")
            else:
                names = files[0]["name"] if len(files) == 1 else f"{len(files)} arquivos"
                self.tip.say(f"{names} no outro computador, pronto para trazer.", "Trazer", lambda: self._bring(files))
            return
        if content.get("image"):
            image = read_image(base64.b64decode(content["image"]), ("jpeg", "png"))
            if image.isNull():
                return
            mime.setImageData(image)
        elif text := content.get("text"):
            mime.setText(text)
        else:
            if not auto:
                self.tip.say("Não há nada copiado no outro computador.")
            return
        QGuiApplication.clipboard().setMimeData(mime)
        if not auto:
            self.tip.say("Pronto para colar aqui.")

    # The files

    def _pick_files(self) -> None:
        if paths := pick_any_files(self.viewer, f"Enviar a {self._name}"):
            self._send_files(paths)

    def _send_copied_files(self) -> bool:
        """The person pastes there files that were copied here."""
        if "files" not in self._can or not self._shares() or not (files := self._files_here()):
            return False
        if self._sent_files == self._copied:
            return False  # They are already there.
        self._sent_files = self._copied
        self._send_files(files)
        return True

    def _send_files(self, paths: list[Path]) -> None:
        files = [path for path in paths if path.is_file()][:MOST_FILES]
        if "files" not in self._can:
            self.tip.say("Atualize o Taskfy do outro computador para enviar arquivos por aqui.")
        elif not files:
            self.tip.say("Só dá para enviar arquivos. Compacte a pasta primeiro.")
        elif self.watch:
            self.watch.send_files(files)

    def _bring(self, files: list[dict]) -> None:
        if self.watch:
            self.watch.fetch_files(files)
        self.view.setFocus()

    def _fetched(self, paths: list) -> None:
        mime = QMimeData()
        mime.setData(OURS, b"1")
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        QGuiApplication.clipboard().setMimeData(mime)
        self.tip.say("Pronto para colar em qualquer pasta daqui. Também está na página Arquivos.")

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


class _Tip(QFrame):
    """Short messages over the image. In full screen the ones of the window would stay behind it."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Card")
        self.text = label("", "", wrap=False)
        self.action = QPushButton()
        self.action.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.action.clicked.connect(self._act)
        self._callback = None
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 10, 12, 10)
        line.setSpacing(12)
        line.addWidget(self.text)
        line.addWidget(self.action)
        self._away = QTimer(self)
        self._away.setSingleShot(True)
        self._away.timeout.connect(self.hide)
        self.hide()

    def say(self, message: str, action: str = "", callback=None) -> None:
        self._show(message, action, callback)
        self._away.start(12_000 if action else 5000)

    def keep(self, message: str) -> None:
        """Stays until the next one. Empty takes it away."""
        if not message:
            if not self._away.isActive():
                self.hide()
            return
        self._show(message, "", None)
        self._away.stop()

    def _show(self, message: str, action: str, callback) -> None:
        room = max(200, self.parentWidget().width() - 240)
        self.text.setText(self.text.fontMetrics().elidedText(message, Qt.TextElideMode.ElideMiddle, room))
        self.text.setAccessibleName(message)
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self._callback = callback
        self.adjustSize()
        self._put()
        self.show()
        self.raise_()

    def _put(self) -> None:
        place = self.parentWidget().rect()
        self.move(QPoint((place.width() - self.width()) // 2, place.height() - self.height() - 24))

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self._put()
        return False

    def _act(self) -> None:
        self.hide()
        if self._callback:
            self._callback()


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

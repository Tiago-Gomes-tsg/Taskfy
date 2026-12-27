from __future__ import annotations

import threading
from pathlib import Path

import segno
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from taskfy.core.about import PHONE_APP
from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import format_moment
from taskfy.link import discovery
from taskfy.link.errors import LinkError
from taskfy.link.pairing import VALID_SECONDS, show_code
from taskfy.link.service import DEFAULT_PORT
from taskfy.ui.components.control_panel import ControlPanel
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.open_folder import warn_if_open
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    open_modal,
    page_layout,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.control_remote import ALLOWED, SCREEN
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.dialogs.knock_dialog import show_number
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.worker import run_in_background

MANUAL = ""


def qr_pixmap(text: str, side: int = 232) -> QPixmap:
    """QR code in black and white on every theme, because cameras need the contrast."""
    matrix = [list(line) for line in segno.make(text, error="m").matrix_iter(scale=1, border=3)]
    image = QImage(len(matrix), len(matrix), QImage.Format.Format_RGB32)
    for y, line in enumerate(matrix):
        for x, dark in enumerate(line):
            image.setPixelColor(x, y, QColor("black" if dark else "white"))
    scale = max(1, side // len(matrix))
    return QPixmap.fromImage(image).scaledToWidth(len(matrix) * scale)


class CodeDialog(QWidget):
    closed = Signal()

    def __init__(self, link, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedWidth(440)
        self.link = link
        code = link.open_code()
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(12)
        root.addWidget(label("Conectar um aparelho", "DialogTitle"))
        root.addWidget(
            label(
                "No outro computador, abra Aparelhos, clique em Entrar em outro computador e digite o "
                "código abaixo. O QR code é para o aplicativo de celular."
            )
        )
        picture = QLabel()
        picture.setPixmap(qr_pixmap(link.invitation(code)))
        picture.setAccessibleName("QR code para conectar o celular")
        root.addWidget(picture, 0, Qt.AlignmentFlag.AlignCenter)
        self.code = label(show_code(code), "PageTitle", wrap=False)
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setAccessibleName(f"Código {show_code(code)}")
        root.addWidget(self.code, 0, Qt.AlignmentFlag.AlignCenter)
        root.addWidget(
            label(
                f"Vale por {VALID_SECONDS // 60} minutos e para um aparelho só. Não mostre para outras pessoas."
            )
        )
        root.addLayout(row(1, button("Fechar", self.closed.emit)))

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        # A code that nobody sees must not stay open. Minimizing the window does not count.
        if not event.spontaneous():
            self.link.desk.close()


class WaitDialog(QWidget):
    """Waits for the click on the other computer, with the number that has to be the same there."""

    closed = Signal()
    numbered = Signal(str)

    def __init__(self, given_up: threading.Event, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedWidth(440)
        self._given_up = given_up
        self.agreed = threading.Event()
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(12)
        root.addWidget(label("Clique em Permitir no outro computador", "DialogTitle"))
        self.about = label("Pedindo para entrar...")
        root.addWidget(self.about)
        self.number = label("", "PageTitle", wrap=False)
        root.addWidget(self.number, 0, Qt.AlignmentFlag.AlignCenter)
        self.same = button("O número é igual", self._agree, "check", primary=True)
        self.same.setEnabled(False)
        root.addLayout(row(1, button("Cancelar", self.closed.emit), self.same))
        self.numbered.connect(self._show_number)

    def _show_number(self, number: str) -> None:
        self.about.setText(
            "Confira se o número é o mesmo nas duas telas e confirme aqui também. Se for diferente, cancele: outra "
            "pessoa da rede pode estar no meio da conexão."
        )
        self.number.setText(show_number(number))
        self.same.setEnabled(True)

    def _agree(self) -> None:
        self.agreed.set()
        self.same.setEnabled(False)
        self.about.setText("Confirmado aqui. Falta clicar em Permitir no outro computador.")

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            self._given_up.set()


class DevicesPage(QWidget):
    data_changed = Signal()
    navigate_requested = Signal(str)
    connect_requested = Signal(str, str)  # The computer whose screen the person wants, and its name.

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.link = services.link
        self.settings = services.settings_service
        self.accounts = services.accounts
        root = page_layout(self, "Aparelhos")
        scroll, content = scroll_column()
        content.setSpacing(12)
        root.addWidget(scroll, 1)

        self.name_input = QLineEdit()
        self.name_input.setMaxLength(60)
        self.name_input.setAccessibleName("Nome deste computador")
        self.name_input.returnPressed.connect(self.save_name)
        name = row(self.name_input, button("Salvar nome", self.save_name, "check"))
        name.setStretch(0, 1)
        self.status = label()
        self.switch = button("Ligar conexão", self.toggle)
        content.addWidget(card("Este computador", name, self.status, row(self.switch, 1))[0])

        self.connect_button = button("Conectar um aparelho", self.show_code, "plus", primary=True)
        self.join_button = button("Entrar em outro computador", self.join)
        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        content.addWidget(
            card("Meus aparelhos", self.list, row(self.connect_button, self.join_button, 1))[0]
        )

        self.offers = QVBoxLayout()
        self.offers.setSpacing(10)
        self.offers_card = card(
            "Suas contas em outro computador",
            label(
                "Os acessos vêm direto do outro computador, cifrados, e ficam no cofre do seu usuário do Windows. Receba só "
                "se este usuário do Windows é seu: quem usar o mesmo usuário também usa as contas."
            ),
            self.offers,
        )[0]
        content.addWidget(self.offers_card)

        content.addWidget(self._phone_app())

        self.control = QCheckBox("Controlar este computador pelo celular e pelos outros computadores")
        self.control.clicked.connect(self.allow_control)
        self.screen = QCheckBox("Mostrar a tela deste computador a quem pode controlar")
        self.screen.clicked.connect(self.allow_screen)
        content.addWidget(
            card(
                "Controle deste computador",
                label(
                    "Música, volume, abrir programas, bloquear a tela, suspender e desligar. Vale só para os aparelhos "
                    "conectados, com este Taskfy aberto ou em segundo plano."
                ),
                self.control,
                self.screen,
                row(
                    label("Usar a tela ao vivo, com mouse e teclado, é liberado aparelho por aparelho na página Tela remota, ou aceito na hora."),
                    button("Abrir Tela remota", lambda: self.navigate_requested.emit("remote"), "tv"),
                ),
            )[0]
        )

        self.folders = QVBoxLayout()
        self.folders.setSpacing(8)
        content.addWidget(
            card(
                "Pastas que aparecem nos seus aparelhos",
                label(
                    "Os livros e as músicas do Taskfy já aparecem. Adicione outras pastas deste "
                    "computador para ver os arquivos delas na página Arquivos dos outros aparelhos."
                ),
                self.folders,
                row(button("Adicionar pasta", self.add_folder, "plus"), 1),
            )[0]
        )
        self.away = label()
        self.away.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content.addWidget(
            card(
                "Usar fora de casa",
                self.away,
                row(
                    button(
                        "Site do Tailscale",
                        lambda: QDesktopServices.openUrl(QUrl("https://tailscale.com/download")),
                    ),
                    1,
                ),
            )[0]
        )
        content.addStretch(1)

    def _phone_app(self) -> QWidget:
        picture = QLabel()
        picture.setPixmap(qr_pixmap(PHONE_APP, 150))
        picture.setAccessibleName("QR code para baixar o aplicativo do celular")
        texts = QVBoxLayout()
        texts.setSpacing(10)
        texts.addWidget(
            label(
                "Aponte a câmera do celular Android para o QR code e abra o arquivo que ele baixar. O Android pede para "
                "permitir a instalação pelo navegador, porque o aplicativo não vem da Play Store. Depois, clique em "
                "Conectar um aparelho. Para atualizar, faça o mesmo: os dados do celular continuam nele."
            )
        )
        texts.addLayout(
            row(
                button("Baixar neste computador", lambda: QDesktopServices.openUrl(QUrl(PHONE_APP)), "download"),
                button("Copiar o endereço", self.copy_phone_app, "copy"),
                1,
            )
        )
        texts.addStretch(1)
        line = row(picture, texts)
        line.setStretch(1, 1)
        return card("Taskfy no celular", line)[0]

    def copy_phone_app(self) -> None:
        QGuiApplication.clipboard().setText(PHONE_APP)
        toast(self, "Endereço copiado.")

    def refresh(self) -> None:
        on = self.link.running()
        if not self.name_input.hasFocus():
            self.name_input.setText(self.link.name)
        self.status.setText(
            "A conexão está ligada. Os outros aparelhos alcançam este computador enquanto o Taskfy "
            "estiver aberto ou em segundo plano."
            if on
            else "A conexão está desligada. Nenhum aparelho consegue entrar neste computador."
        )
        self.switch.setText("Desligar conexão" if on else "Ligar conexão")

        self.control.setChecked(self.settings.get_bool(ALLOWED))
        self.screen.setChecked(self.settings.get_bool(SCREEN))
        self.screen.setEnabled(self.control.isChecked())
        address = discovery.tailscale_address(discovery.own_addresses())
        self.away.setText(
            f"O Tailscale está ligado neste computador, no endereço {address}. Sincronize cada aparelho uma vez em casa, "
            "e depois ele alcança este computador de qualquer rede com o Tailscale ligado."
            if address
            else "Na mesma rede tudo já funciona. Para usar de outro lugar, instale o Tailscale neste computador e nos "
            "outros aparelhos, com a mesma conta, e abra o Taskfy de novo. Ele é gratuito para uso pessoal e não "
            "precisa abrir portas no roteador."
        )

        clear_layout(self.list)
        devices = self.link.devices()
        for device in devices:
            seen = format_moment(device.last_seen, fallback="nunca")
            state = (
                "Conectado agora"
                if self.link.online(device.device_id)
                else f"Visto por último: {seen}"
            )
            kind = "Celular" if device.kind == "phone" else "Computador"
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(ElidedLabel(device.name, "TaskTitle"))
            gives = self.accounts.gives_to(device.device_id)
            texts.addWidget(label(f"{kind}. {state}{'. Recebe as suas contas' if gives else ''}", wrap=False))
            line = row(
                texts,
                self._accounts_button(device, gives),
                *self._computer_buttons(device),
                button("Remover", lambda d=device: self.confirm_remove(d), "delete", danger=True),
            )
            line.setStretch(0, 1)
            self.list.addLayout(line)
        if not devices:
            self.list.addWidget(
                label("Nenhum aparelho conectado ainda. Só entra quem você permitir aqui ou quem usar um código gerado aqui.")
            )

        self._show_offers({device.device_id: device.name for device in devices})

        for gone in self.link.taken_out():
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(ElidedLabel(gone["name"], "TaskTitle"))
            texts.addWidget(label(f"Removido por {gone['by']}, {format_moment(gone['at'])}. Já não entra aqui."))
            line = row(
                texts,
                button("Manter fora", lambda g=gone: self.link.keep_out(g["id"])),
                button("Trazer de volta", lambda g=gone: self.confirm_return(g)),
            )
            line.setStretch(0, 1)
            self.list.addLayout(line)

        clear_layout(self.folders)
        for folder in self.link.chosen_folders():
            remove = button("Parar de mostrar", lambda f=folder: self.remove_folder(f))
            line = row(ElidedLabel(str(folder), ""), remove)
            line.setStretch(0, 1)
            self.folders.addLayout(line)

    def _accounts_button(self, device, gives: bool) -> QWidget:
        if gives:
            return button("Parar de passar contas", lambda: self.stop_giving(device))
        return button("Passar contas", lambda: self.offer_accounts(device))

    def offer_accounts(self, device) -> None:
        """Only this click lets the device take them. It also has to say yes there."""
        names = self.accounts.names()
        what = f"Hoje são: {', '.join(names)}. " if names else "Ainda não há nenhuma conectada aqui. "

        def give() -> None:
            try:
                self.accounts.give_to(device.device_id, True)
            except TaskfyError as exc:
                toast(self, str(exc))
            else:
                toast(self, f"Agora aceite em {device.name}, em Aparelhos.")
            self.refresh()

        confirm(
            self,
            f"Passar suas contas para {device.name}?",
            f"{what}As que você conectar depois também vão. Quem estiver com esse aparelho poderá usar as contas, então só passe "
            "para um aparelho seu. No Google, no Spotify e no Discord ainda falta entrar uma vez nele. O login do Claude não vai.",
            "Passar",
            give,
        )

    def stop_giving(self, device) -> None:
        self.accounts.give_to(device.device_id, False)
        given = self.accounts.given_to(device.device_id)
        toast(self, "As próximas contas não vão mais." + (" As que ele já recebeu continuam nele." if given else ""))
        self.refresh()

    def _show_offers(self, names: dict[str, str]) -> None:
        clear_layout(self.offers)
        for device_id, accounts in self.accounts.offers():
            line = row(
                label(f"{names.get(device_id, 'Outro computador')} pode passar: {', '.join(accounts)}."),
                button("Agora não", lambda key=device_id: self.refuse_accounts(key)),
                button("Receber", lambda key=device_id: self.take_accounts(key), "check", primary=True),
            )
            line.setStretch(0, 1)
            self.offers.addLayout(line)
        for device_id, name in names.items():
            if self.accounts.takes_from(device_id):
                line = row(
                    label(f"Este computador recebe as contas de {name}."),
                    button("Parar de receber", lambda key=device_id: self.refuse_accounts(key)),
                )
                line.setStretch(0, 1)
                self.offers.addLayout(line)
            elif self.accounts.refused(device_id):
                line = row(
                    label(f"As contas de {name} não vêm para cá."),
                    button("Receber", lambda key=device_id: self.take_accounts(key)),
                )
                line.setStretch(0, 1)
                self.offers.addLayout(line)
        if missing := self.accounts.missing_sign_in():
            pages = {"google": "google", "spotify": "spotify", "discord": "live"}
            line = row(
                label("Falta só entrar uma vez neste computador:"),
                *(button(name, lambda key=key: self.navigate_requested.emit(pages[key])) for key, name in missing),
            )
            line.setStretch(0, 1)
            self.offers.addLayout(line)
        self.offers_card.setVisible(self.offers.count() > 0)

    def refuse_accounts(self, device_id: str) -> None:
        self.accounts.stop_taking(device_id)
        self.refresh()

    def take_accounts(self, device_id: str) -> None:
        def done(names: list[str]) -> None:
            toast(self, f"Recebido: {', '.join(names)}." if names else "Nada novo para receber agora.")
            self.refresh()

        run_busy(self, "Recebendo as contas...", lambda: self.accounts.answer_offer(device_id, True), done, "Não foi possível receber.")

    def _computer_buttons(self, device) -> list[QWidget]:
        if not device.port:
            return []
        start = button("Conectar", lambda: self.connect_requested.emit(device.device_id, device.name), "tv", primary=True)
        start.setAccessibleName(f"Ver e usar a tela de {device.name}")
        return [start, button("Som e programas", lambda: self.open_control(device), "settings")]

    def save_name(self) -> None:
        try:
            self.link.rename(self.name_input.text())
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        toast(self, "Nome salvo.")

    def toggle(self) -> None:
        try:
            self.link.set_enabled(not self.link.running())
        except OSError:
            toast(self, "Não foi possível ligar a conexão neste computador.")
        self.refresh()

    def allow_control(self, on: bool) -> None:
        if not on:
            self.settings.set_bool(ALLOWED, False)
            # Otherwise the next permission, given to one device, would show the screen to all of them again.
            self.settings.set_bool(SCREEN, False)
            self.screen.setChecked(False)
            self.screen.setEnabled(False)
            return
        self.control.setChecked(False)  # Until it is confirmed.

        def allow() -> None:
            self.settings.set_bool(ALLOWED, True)
            self.control.setChecked(True)
            self.screen.setEnabled(True)

        confirm(
            self,
            "Liberar o controle?",
            "Quem estiver com um aparelho conectado ao seu grupo poderá mexer no som, no Spotify e no papel de parede, abrir programas e "
            "jogos, ver, minimizar e fechar as janelas abertas, bloquear, suspender e desligar este computador.",
            "Liberar",
            allow,
        )

    def allow_screen(self, on: bool) -> None:
        if not on:
            self.settings.set_bool(SCREEN, False)
            return
        self.screen.setChecked(False)

        def allow() -> None:
            self.settings.set_bool(SCREEN, True)
            self.screen.setChecked(True)

        confirm(
            self,
            "Mostrar a tela?",
            "Quem pode controlar este computador também verá tudo o que estiver aberto nele, como mensagens e senhas "
            "à mostra. A imagem vai direto para o aparelho e não é guardada.",
            "Mostrar",
            allow,
        )

    def open_control(self, device) -> None:
        panel = ControlPanel(self.link, device)
        panel.closed.connect(open_modal(self, panel).close)

    def show_code(self) -> None:
        known = {device.device_id for device in self.link.devices()}
        try:
            dialog = CodeDialog(self.link)
        except OSError:
            toast(self, "Não foi possível ligar a conexão neste computador.")
            return
        self.refresh()
        overlay = open_modal(self, dialog)
        dialog.closed.connect(overlay.close)
        watch = QTimer(dialog)
        dialog.closed.connect(watch.stop)

        def look() -> None:
            new = [device for device in self.link.devices() if device.device_id not in known]
            if new:
                watch.stop()
                overlay.close()
                toast(self, f"{new[0].name} foi conectado.")
                self.refresh()
                if self.accounts.names():
                    self.offer_accounts(new[0])
            elif not self.link.desk.is_open():
                watch.stop()
                overlay.close()
                toast(self, "O código não vale mais. Gere outro para tentar de novo.")

        watch.timeout.connect(look)
        watch.start(500)

    def join(self) -> None:
        run_busy(self, "Procurando aparelhos na rede...", self.link.nearby, self.ask_code)

    def ask_code(self, answers: list[dict]) -> None:
        # The same device can answer through more than one network.
        found = list({device["id"]: device for device in reversed(answers)}.values())[::-1]
        options = [(f"{device['name']} ({device['address']})", device["id"]) for device in found]
        options.append(("Digitar o endereço", MANUAL))
        by_id = {device["id"]: device for device in found}

        def submit(values: dict) -> None:
            if device := by_id.get(values["device"]):
                address, port = device["address"], device["port"]
            else:
                address, _colon, port = values["address"].strip().partition(":")
                port = int(port) if port.isdigit() and 0 < int(port) < 65536 else DEFAULT_PORT
                if not address:
                    raise LinkError("Digite o endereço do outro aparelho.")
            if not values["code"].strip():
                self.ask_permission(address, port)
                return
            run_busy(
                self,
                "Conectando...",
                lambda: self.link.join(address, port, values["code"]),
                lambda peer: (toast(self, f"Conectado a {peer.name}."), self.refresh()),
                "Não foi possível conectar.",
            )

        fields = [
            Field("device", "Aparelho", value=options[0][1], kind="choice", options=tuple(options)),
            Field("address", "Endereço", hint="Só se o aparelho não aparecer na lista"),
            Field("code", "Código", limit=20, hint="Opcional. Sem ele, permita no outro computador"),
        ]
        open_form(self, "Entrar em outro computador", fields, submit, "Conectar")

    def ask_permission(self, address: str, port: int) -> None:
        given_up = threading.Event()
        dialog = WaitDialog(given_up)
        overlay = open_modal(self, dialog)
        dialog.closed.connect(overlay.close)

        def done(peer) -> None:
            if peer:
                overlay.close()
                toast(self, f"Conectado a {peer.name}.")
                self.refresh()

        def failed(error: str) -> None:
            if not given_up.is_set():
                overlay.close()
                toast(self, last_line(error, "Não foi possível conectar."))

        run_in_background(
            self,
            lambda: self.link.ask_to_join(address, port, dialog.numbered.emit, given_up, dialog.agreed),
            done,
            failed,
        )

    def confirm_return(self, gone: dict) -> None:
        def back() -> None:
            try:
                self.link.bring_back(gone["id"])
            except TaskfyError as exc:
                toast(self, str(exc))
            self.refresh()

        confirm(
            self,
            f"Trazer {gone['name']} de volta?",
            f"{gone['by']} o removeu. Se ele foi perdido ou não é seu, deixe fora. Se você não fez essa remoção, "
            f"remova {gone['by']} da lista também.",
            "Trazer de volta",
            back,
        )

    def confirm_remove(self, device) -> None:
        brought = self.link.brought_by(device.device_id)
        text = (
            "Ele deixa de entrar neste computador agora, e nos outros assim que eles sincronizarem. "
            "O que já foi copiado para ele continua lá."
        )
        if given := self.accounts.given_to(device.device_id):
            text += f" Ele recebeu acesso a: {', '.join(given)}. Se ele foi perdido, troque também esses acessos no site de cada um."
        if brought:
            text += " Os aparelhos abaixo entraram no grupo por meio dele. Marque os que você não reconhece, para saírem juntos."
        elif self.link.has_unknown_origin():
            text += " Confira também a lista: um aparelho que ele trouxe para o grupo só sai se você o remover."
        dialog = ConfirmDialog(f"Remover {device.name}?", text, confirm_text="Remover", destructive=True)
        marks = [(QCheckBox(peer.name.replace("&", "&&")), peer.device_id) for peer in brought]
        for mark, _id in marks:
            dialog.extra.addWidget(mark)
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def remove() -> None:
            chosen = [key for mark, key in marks if mark.isChecked()]
            overlay.close()
            for key in (*chosen, device.device_id):
                self.link.remove_device(key)
            self.refresh()

        dialog.confirmed.connect(remove)

    def add_folder(self) -> None:
        def share() -> None:
            try:
                self.link.share_folder(folder)
            except TaskfyError as exc:
                toast(self, str(exc))
            self.refresh()

        if folder := pick_folder(self, "Mostrar esta pasta nos meus aparelhos", Path.home()):
            warn_if_open(self, folder, share)

    def remove_folder(self, folder) -> None:
        self.link.unshare_folder(folder)
        self.refresh()

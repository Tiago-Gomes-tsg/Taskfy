from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QLineEdit, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import format_moment
from taskfy.link.phones import Notice
from taskfy.ui.components.empty_state import EmptyState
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
from taskfy.ui.phone_door import CLIP, NOTICES, POPUP

HIDDEN = "Escondido aqui porque parece ter um código ou uma senha. Veja no celular."
ON_PHONE = "No celular, abra Mais, Celular e computador, e ligue o que quiser usar."


class PhonePage(QWidget):
    """The notices of the phone, what is copied between the two and the button that makes it ring."""

    navigate_requested = Signal(str)

    def __init__(self, services, door, parent=None):
        super().__init__(parent)
        self.door, self.settings = door, services.settings_service
        self._drafts: dict[tuple[str, str], str] = {}
        self._waiting = False
        root = page_layout(self, "Celular")
        self.none = QWidget()
        column = QVBoxLayout(self.none)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(EmptyState("Nenhum celular conectado", "Conecte o seu em Aparelhos para ver os avisos dele aqui, copiar em um e colar no outro."))
        column.addLayout(row(1, button("Abrir Aparelhos", lambda: self.navigate_requested.emit("devices"), "devices", primary=True), 1))
        column.addStretch(1)
        root.addWidget(self.none, 1)

        self.area, content = scroll_column()
        content.setSpacing(12)
        root.addWidget(self.area, 1)
        self.phones, self.phones_list = card("Seu celular")
        content.addWidget(self.phones)
        self.clip = self._switch("Copiar em um e colar no outro", CLIP)
        self.send = button("Mandar o que está copiado", self.send_copied, "upload")
        clip_card, _layout = card(
            "Copiar e colar",
            self.clip,
            label(
                "O que você copiar aqui vai para o celular na hora: textos, links e imagens. O Android não deixa o caminho de volta ser "
                "automático, então no celular é preciso um toque em Copiar para o PC, no menu Compartilhar ou no aviso do Taskfy. Senhas, códigos e "
                "números de cartão não são mandados sozinhos."
            ),
            row(self.send, 1),
        )
        content.addWidget(clip_card)
        self.show_notices = self._switch("Mostrar os avisos do celular neste computador", NOTICES)
        self.popup = self._switch("Avisar no canto da tela quando chegar um", POPUP)
        self.notices_note = label()
        notices_card, layout = card("Avisos", self.show_notices, self.popup, self.notices_note)
        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        layout.addLayout(self.list)
        content.addWidget(notices_card)
        content.addStretch(1)
        door.changed.connect(self._changed)

    def _switch(self, text: str, key: str) -> QCheckBox:
        box = QCheckBox(text)
        box.clicked.connect(lambda on: self.door.turn(key, on))
        return box

    def _changed(self) -> None:
        if not self.isVisible():
            return
        writing = self.focusWidget()
        if isinstance(writing, QLineEdit) and writing.hasFocus() and writing.text():
            self._waiting = True  # A new notice does not take the field away from who is writing.
            return
        self.refresh()

    def _after_writing(self) -> None:
        if self._waiting:
            self.refresh()

    def refresh(self) -> None:
        self._waiting = False
        devices = self.door.devices()
        self.none.setVisible(not devices)
        self.area.setVisible(bool(devices))
        self.clip.setChecked(self.settings.get_bool(CLIP))
        self.show_notices.setChecked(self.settings.get_bool(NOTICES))
        self.popup.setChecked(self.door.popups())
        self.popup.setEnabled(self.show_notices.isChecked())
        self.send.setEnabled(self.clip.isChecked())
        self._fill_phones(devices)
        self._fill_notices(devices)

    @refills(lambda self: self.phones_list)
    def _fill_phones(self, devices: list) -> None:
        title = self.phones_list.itemAt(0).widget()
        self.phones_list.removeWidget(title)
        clear_layout(self.phones_list)
        self.phones_list.addWidget(title)
        for peer in devices:
            online, met = self.door.link.online(peer.device_id), self.door.phones.met(peer.device_id)
            allowed = [
                text
                for name, text in (("notices", "avisos"), ("clip", "copiar e colar"), ("ring", "tocar"))
                if self.door.phones.allows(peer.device_id, name)
            ]
            if not online:
                state = "Fora de alcance agora"
            elif not met or not allowed:
                state = f"Ligado. {ON_PHONE}"
            else:
                state = f"Ligado, com permissão para: {', '.join(allowed)}"
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(ElidedLabel(peer.name, "TaskTitle"))
            texts.addWidget(label(state))
            find = button("Achar meu celular", lambda key=peer.device_id: self.ring(key), "notification", primary=True)
            find.setEnabled(online and "tocar" in allowed)
            stop = button("Parar", lambda key=peer.device_id: self.ring(key, False), "stop")
            stop.setEnabled(find.isEnabled())
            line = row(texts, find, stop)
            line.setStretch(0, 1)
            self.phones_list.addLayout(line)

    @refills(lambda self: self.list)
    def _fill_notices(self, devices: list) -> None:
        clear_layout(self.list)
        on = self.show_notices.isChecked()
        notices = self.door.phones.notices() if on else []
        ready = any(self.door.phones.allows(peer.device_id, "notices") for peer in devices)
        self.notices_note.setText(
            "Os avisos ficam só na memória, enquanto o Taskfy está aberto."
            if notices or not on
            else "Nenhum aviso agora."
            if ready
            else f"Falta permitir no celular. {ON_PHONE} Lá você também escolhe de quais aplicativos."
        )
        apps: dict[tuple[str, str], list[Notice]] = {}
        for notice in notices:
            apps.setdefault((notice.phone, notice.app), []).append(notice)
        for group in apps.values():
            self.list.addWidget(label(group[0].name, "SectionTitle", wrap=False))
            for notice in group:
                self.list.addWidget(self._notice(notice))

    def _notice(self, notice: Notice) -> QWidget:
        title = ElidedLabel(notice.title or notice.name, "TaskTitle")
        top = row(title, label(format_moment(notice.when), wrap=False), button("", lambda: self.door.dismiss(notice), "close", tooltip="Dispensar no celular também"))
        top.setStretch(0, 1)
        frame, layout = card("", top, label(HIDDEN if notice.hidden else notice.text))
        if notice.can_reply:
            field = QLineEdit(self._drafts.get((notice.phone, notice.key), ""))
            field.setMaxLength(4000)
            field.setPlaceholderText("Responder")
            field.setAccessibleName(f"Responder a {notice.title or notice.name}")
            field.textChanged.connect(lambda text: self._drafts.__setitem__((notice.phone, notice.key), text))
            field.editingFinished.connect(self._after_writing)
            field.returnPressed.connect(lambda: self.reply(notice, field))
            line = row(field, button("Enviar", lambda: self.reply(notice, field), "next"))
            line.setStretch(0, 1)
            layout.addLayout(line)
        return frame

    def reply(self, notice: Notice, field: QLineEdit) -> None:
        if self._try(lambda: self.door.reply(notice, field.text()), "Resposta enviada ao celular."):
            field.clear()
            self._drafts.pop((notice.phone, notice.key), None)

    def ring(self, phone: str, on: bool = True) -> None:
        self._try(lambda: self.door.ring(phone, on), "O celular vai tocar bem alto por até 1 minuto." if on else "O celular vai parar.")

    def send_copied(self) -> None:
        def send() -> None:
            self._try(self.door.send_copied, "Mandado para o celular.")

        if self.door.copied_is_private():
            confirm(self, "Mandar mesmo assim?", "O que está copiado parece ser uma senha, um código ou um número de cartão.", "Mandar", send)
        else:
            send()

    def _try(self, work, done: str) -> bool:
        try:
            work()
        except TaskfyError as error:
            toast(self, str(error))
            return False
        toast(self, done)
        return True

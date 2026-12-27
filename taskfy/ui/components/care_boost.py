from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QPlainTextEdit, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.integrations.system import boost
from taskfy.ui.components.care_parts import Work
from taskfy.ui.components.check_list import open_link
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    open_modal,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background


class BoostPanel(QWidget):
    """What opens with Windows, light settings and ready scripts. Each one says what it does before it runs."""

    def __init__(self, _service):
        super().__init__()
        self.loaded = False
        self.script_buttons = {
            script.key: button("Rodar", lambda one=script: self.ask(one), "shield" if script.administrator else "play")
            for script in boost.SCRIPTS
        }
        self.work = Work(*self.script_buttons.values())
        area, column = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.work)
        root.addWidget(area, 1)

        head = row(label("Abrem junto com o Windows", "SectionTitle", wrap=False), 1,
                   button("Abrir no Windows", lambda: open_link("ms-settings:startupapps")))  # fmt: skip
        column.addLayout(head)
        column.addWidget(label("É o que mais pesa para ligar o computador. Desligar aqui não desinstala: é a mesma chave do Gerenciador de Tarefas."))
        holder = QWidget()
        self.startup = QVBoxLayout(holder)
        self.startup.setContentsMargins(0, 0, 0, 0)
        self.startup.setSpacing(6)
        column.addWidget(holder)
        column.addSpacing(8)

        column.addWidget(label("Ajustes", "SectionTitle"))
        column.addWidget(label("Valem para o seu usuário e voltam ao padrão do Windows quando você desmarca."))
        self.tweaks: dict[str, QCheckBox] = {}
        for tweak in boost.TWEAKS:
            box = self.tweaks[tweak.key] = QCheckBox()
            box.setAccessibleName(tweak.title)
            box.clicked.connect(lambda on, one=tweak: self.set_tweak(one, on))
            column.addWidget(_line(tweak.title, tweak.text, box))
        column.addSpacing(8)

        column.addWidget(label("Scripts prontos", "SectionTitle"))
        column.addWidget(label("Os que têm o escudo pedem administrador ao Windows e abrem em uma janela própria, para você acompanhar."))
        for script in boost.SCRIPTS:
            see = button("Ver script", lambda one=script: self.show_code(one))
            column.addWidget(_line(script.title, script.text, see, self.script_buttons[script.key]))
        column.addStretch(1)

    def refresh(self) -> None:
        for tweak in boost.TWEAKS:
            self.tweaks[tweak.key].setChecked(boost.is_on(tweak))
        run_in_background(self, boost.startup_entries, self._show_startup)

    @refills(lambda self: self.startup)
    def _show_startup(self, entries: list[boost.StartupEntry]) -> None:
        clear_layout(self.startup)
        self.loaded = True
        for entry in entries:
            box = QCheckBox()
            box.setChecked(entry.on)
            box.setEnabled(entry.mine)
            box.setAccessibleName(f"Abrir {entry.name} com o Windows")
            if not entry.mine:
                box.setToolTip("Vale para todos os usuários. Mude no Windows.")
            box.clicked.connect(lambda on, one=entry, it=box: self.set_startup(one, on, it))
            line = _line(entry.name, entry.command, box, elide=True)
            line.setToolTip(plain_tip(entry.command))
            self.startup.addWidget(line)
        if not entries:
            self.startup.addWidget(label("Nenhum programa abre junto com o Windows."))

    def set_startup(self, entry: boost.StartupEntry, on: bool, box: QCheckBox) -> None:
        try:
            boost.set_startup(entry, on)
            toast(self, f"{entry.name} {'vai' if on else 'não vai mais'} abrir com o Windows.")
        except TaskfyError as exc:
            box.setChecked(not on)
            toast(self, str(exc))

    def set_tweak(self, tweak: boost.Tweak, on: bool) -> None:
        try:
            boost.set_on(tweak, on)
        except TaskfyError as exc:
            toast(self, str(exc))
        self.tweaks[tweak.key].setChecked(boost.is_on(tweak))

    def show_code(self, script: boost.Script) -> None:
        dialog = ConfirmDialog(script.title, script.text, confirm_text="Rodar", cancel_text="Fechar")
        code = QPlainTextEdit(script.code)
        code.setObjectName("CodeText")
        code.setReadOnly(True)
        code.setFixedHeight(120)
        dialog.extra.addWidget(code)
        dialog.accept_button.setEnabled(not self.work.running)
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: (overlay.close(), self.run(script)))

    def ask(self, script: boost.Script) -> None:
        confirm(self, script.title, script.text, "Rodar", lambda: self.run(script))

    def run(self, script: boost.Script) -> None:
        text = "Acompanhe na janela que o Windows abriu." if script.administrator else "Rodando..."
        self.work.stop_button.hide()  # Half of a repair is worse than waiting for it.
        self.work.start(text, lambda _stop: boost.run(script), lambda answer: toast(self, f"{script.title}: {answer}"), "O script não terminou.")


def _line(title: str, text: str, *controls: QWidget, elide: bool = False) -> QFrame:
    frame = QFrame()
    frame.setObjectName("TaskCard")
    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addWidget(ElidedLabel(title, "TaskTitle"))
    texts.addWidget(ElidedLabel(text, "Muted") if elide else label(text))
    layout = row(texts, *controls)
    layout.setStretch(0, 1)
    layout.setContentsMargins(14, 8, 12, 9)
    for control in controls:
        layout.setAlignment(control, Qt.AlignmentFlag.AlignVCenter)
    frame.setLayout(layout)
    return frame

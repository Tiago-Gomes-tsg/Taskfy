from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel

from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog


def show_number(number: str) -> str:
    return f"{number[:3]} {number[3:]}"


class KnockDialog(ConfirmDialog):
    """Asks the owner of this computer whether a device may enter."""

    def __init__(self, name: str, number: str, parent=None):
        super().__init__(
            f"Permitir {name}?",
            "Este aparelho vai ver suas tarefas e seus arquivos compartilhados, e usar o que você liberou "
            "neste computador. Só permita se foi você que pediu e se o número abaixo é igual ao dele.",
            confirm_text="Permitir",
            cancel_text="Não permitir",
            parent=parent,
        )
        line = QLabel(show_number(number))
        line.setObjectName("PageTitle")
        line.setAccessibleName(f"Número {show_number(number)}")
        self.layout().insertWidget(2, line, 0, Qt.AlignmentFlag.AlignCenter)
        # The dialog opens by itself, maybe under a click that was meant for something else.
        self.accept_button.setEnabled(False)
        QTimer.singleShot(700, self, lambda: self.accept_button.setEnabled(True))

from __future__ import annotations

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class GeminiPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.thread_pool = QThreadPool.globalInstance()
        self.loading = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("IA Gemini")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        root.addWidget(self.status)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        row = QHBoxLayout()
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("Cole a chave API do Gemini")
        show = QPushButton("Mostrar")
        show.setIcon(icon("ai"))
        show.clicked.connect(self.toggle_key)
        row.addWidget(self.key_input, 1)
        row.addWidget(show)
        root.addLayout(row)

        actions = QHBoxLayout()
        for text, callback in [
            ("Validar", self.validate_key),
            ("Salvar", self.save_key),
            ("Apagar", self.delete_key),
        ]:
            button = QPushButton(text)
            if text == "Salvar":
                button.setObjectName("PrimaryButton")
                button.setIcon(icon("check"))
            elif text == "Apagar":
                button.setIcon(icon("delete"))
            else:
                button.setIcon(icon("ai"))
            button.clicked.connect(callback)
            actions.addWidget(button)
        root.addLayout(actions)

        tutorial = QTextEdit()
        tutorial.setReadOnly(True)
        tutorial.setText(
            "Tutorial rápido:\n"
            "1. Acesse o Google AI Studio.\n"
            "2. Crie uma API Key.\n"
            "3. Cole a chave no Taskfy e valide.\n"
            "4. Restrinja a chave para Gemini API quando possível.\n"
            "5. Nunca publique a chave em repositórios, prints, logs ou vídeos.\n\n"
            "A IA é opcional. Sem chave, o app continua local e as ações de IA ficam bloqueadas."
        )
        root.addWidget(tutorial, 1)

    def refresh(self) -> None:
        status = self.services.gemini.status()
        self.status.setText(f"Status: {status}")

    def toggle_key(self) -> None:
        mode = self.key_input.echoMode()
        self.key_input.setEchoMode(
            QLineEdit.EchoMode.Normal
            if mode == QLineEdit.EchoMode.Password
            else QLineEdit.EchoMode.Password
        )

    def save_key(self) -> None:
        try:
            self.services.gemini.save_key(self.key_input.text())
            self.notice.show_message("Chave salva com armazenamento seguro.")
            self.refresh()
            self.data_changed.emit()
        except Exception as exc:
            self.notice.show_message(str(exc))

    def validate_key(self) -> None:
        self.loading = self.window().show_loading("Validando Gemini...")
        worker = Worker(self.services.gemini.validate_key, self.key_input.text() or None)
        worker.signals.finished.connect(lambda _result: self._validate_done())
        worker.signals.failed.connect(self._validate_failed)
        self.thread_pool.start(worker)

    def _validate_done(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message("Chave valida.")
        self.refresh()
        self.data_changed.emit()

    def _validate_failed(self, error: str) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message(error.splitlines()[-1] if error else "Erro ao validar chave.")

    def delete_key(self) -> None:
        self.services.gemini.delete_key()
        self.key_input.clear()
        self.notice.show_message("Chave Gemini apagada.")
        self.refresh()
        self.data_changed.emit()

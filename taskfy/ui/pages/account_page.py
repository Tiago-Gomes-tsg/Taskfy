from __future__ import annotations

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.file_validation import MAX_PROFILE_NAME_LENGTH
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class AccountPage(QWidget):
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

        title = QLabel("Conta")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        self.status = QLabel()
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Nome do perfil local")
        self.name_input.setMaxLength(MAX_PROFILE_NAME_LENGTH)
        self.privacy_mode = QCheckBox("Modo privacidade")
        root.addWidget(self.name_input)
        root.addWidget(self.privacy_mode)

        row = QHBoxLayout()
        self.save_button = QPushButton("Salvar perfil")
        self.save_button.setObjectName("PrimaryButton")
        self.save_button.setIcon(icon("check"))
        self.save_button.clicked.connect(self.save_profile)
        self.google_button = QPushButton("Conectar Google")
        self.google_button.setIcon(icon("google"))
        self.google_button.clicked.connect(self.toggle_google)
        row.addWidget(self.save_button)
        row.addWidget(self.google_button)
        row.addStretch(1)
        root.addLayout(row)
        root.addStretch(1)

    def refresh(self) -> None:
        profile = self.services.profile_service.get_profile()
        self.name_input.setText(profile.name)
        self.privacy_mode.setChecked(profile.privacy_mode)
        if self.services.google_auth.is_connected():
            self.status.setText(f"Google conectado: {self.services.google_auth.connected_email() or ''}")
            self.google_button.setText("Desconectar Google")
        else:
            self.status.setText(
                "Crie um perfil local para usar o Taskfy. Google é opcional para Calendar, Drive e Gmail."
            )
            self.google_button.setText("Conectar Google")

    def save_profile(self) -> None:
        try:
            self.services.profile_service.update_profile(
                name=self.name_input.text(),
                privacy_mode=self.privacy_mode.isChecked(),
            )
            self.notice.show_message("Perfil salvo.")
            self.refresh()
            self.data_changed.emit()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def toggle_google(self) -> None:
        self.google_button.setEnabled(False)
        connected = self.services.google_auth.is_connected()
        message = "Desconectando Google..." if connected else "Conectando Google..."
        self.loading = self.window().show_loading(message)
        callback = self.services.google_auth.disconnect if connected else self.services.google_auth.connect
        worker = Worker(callback)
        worker.signals.finished.connect(lambda _result: self._google_done(""))
        worker.signals.failed.connect(self._google_done)
        self.thread_pool.start(worker)

    def _google_done(self, message: str) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.google_button.setEnabled(True)
        if message:
            self.notice.show_message(message.splitlines()[-1])
        else:
            self.notice.show_message("Estado do Google atualizado.")
        self.refresh()
        self.data_changed.emit()

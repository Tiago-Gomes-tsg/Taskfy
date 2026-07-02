from __future__ import annotations

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class CalendarPage(QWidget):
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
        title = QLabel("Calendário")
        title.setObjectName("PageTitle")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.connect_button = QPushButton("Conectar Google")
        self.connect_button.setObjectName("PrimaryButton")
        self.connect_button.setIcon(icon("google"))
        self.connect_button.clicked.connect(self.connect_google)
        root.addWidget(title)
        root.addWidget(self.status)
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        root.addWidget(self.connect_button)
        root.addStretch(1)

    def refresh(self) -> None:
        if self.services.google_auth.is_connected():
            self.status.setText(
                "Google conectado. Tarefas marcadas para sincronizacao podem criar ou atualizar eventos."
            )
            self.connect_button.setText("Desconectar Google")
        else:
            self.status.setText(
                "O Taskfy funciona localmente sem Google. Conecte apenas para Calendar, Drive e Gmail."
            )
            self.connect_button.setText("Conectar Google")

    def connect_google(self) -> None:
        self.connect_button.setEnabled(False)
        message = "Desconectando Google..." if self.services.google_auth.is_connected() else "Conectando Google..."
        self.loading = self.window().show_loading(message)
        callback = (
            self.services.google_auth.disconnect
            if self.services.google_auth.is_connected()
            else self.services.google_auth.connect
        )
        worker = Worker(callback)
        worker.signals.finished.connect(lambda _result: self._google_done())
        worker.signals.failed.connect(self._google_failed)
        self.thread_pool.start(worker)

    def _google_done(self) -> None:
        self._close_loading()
        self.connect_button.setEnabled(True)
        self.notice.show_message("Estado do Google atualizado.")
        self.refresh()
        self.data_changed.emit()

    def _google_failed(self, error: str) -> None:
        self._close_loading()
        self.connect_button.setEnabled(True)
        self.notice.show_message(error.splitlines()[-1] if error else "Falha ao conectar Google.")

    def _close_loading(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None

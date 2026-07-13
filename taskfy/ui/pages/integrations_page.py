from __future__ import annotations

from PySide6.QtCore import QThreadPool, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_google_oauth_client
from taskfy.ui.utils.worker import Worker


class CalendarPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.thread_pool = QThreadPool.globalInstance()
        self.loading = None
        self.sync_worker = None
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
        self.import_button = QPushButton("Importar OAuth JSON")
        self.import_button.setProperty("buttonRole", "toolbar")
        self.import_button.setIcon(icon("upload"))
        self.import_button.clicked.connect(self.import_google_client)
        root.addWidget(title)
        root.addWidget(self.status)
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        root.addWidget(self.import_button)
        root.addWidget(self.connect_button)
        tutorial = QTextEdit()
        tutorial.setReadOnly(True)
        tutorial.setMaximumHeight(190)
        tutorial.setText(
            "Como conectar Google Calendar:\n"
            "1. Acesse Google Cloud Console > APIs e servicos.\n"
            "2. Crie ou selecione um projeto.\n"
            "3. Ative Google Calendar API. Ative Drive API e Gmail API se quiser usar essas integracoes.\n"
            "4. Em Credenciais, crie um ID do cliente OAuth do tipo Aplicativo para computador.\n"
            "5. Baixe o JSON do OAuth Client.\n"
            "6. Clique em Importar OAuth JSON no Taskfy e selecione esse arquivo.\n"
            "7. Clique em Conectar Google e autorize no navegador.\n\n"
            "Isso nao e a chave API do Gemini. Gemini usa API Key do Google AI Studio; "
            "Calendar usa OAuth Client JSON para pedir permissao da sua conta Google."
        )
        root.addWidget(tutorial)
        hint = QLabel(
            "Tarefas com prazo aparecem aqui. Quando o Google estiver conectado, sincronize uma tarefa para criar o evento."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.list_layout = QVBoxLayout(self.content)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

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
        self.connect_button.setEnabled(
            self.services.google_auth.is_connected() or self.services.google_auth.has_client_secret()
        )
        self._refresh_tasks()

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

    def import_google_client(self) -> None:
        path = pick_google_oauth_client(self)
        if not path:
            return
        try:
            target = self.services.google_auth.configure_client_secret(path)
        except Exception as exc:
            self.notice.show_message(str(exc))
            return
        self.notice.show_message(f"OAuth JSON importado localmente: {target}")
        self.refresh()
        self.data_changed.emit()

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

    def _refresh_tasks(self) -> None:
        self._clear_tasks()
        tasks = [
            task
            for task in self.services.task_service.list_tasks(sort_by="due")
            if task.due_datetime or task.start_datetime or task.end_datetime
        ]
        if not tasks:
            empty = QLabel("Nenhuma tarefa com prazo. Defina um prazo em uma tarefa para ela aparecer aqui.")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return
        for task in tasks:
            self.list_layout.addWidget(self._task_row(task))
        self.list_layout.addStretch(1)

    def _task_row(self, task) -> QFrame:
        row = QFrame()
        row.setObjectName("TaskCard")
        layout = QVBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel(task.title)
        title.setObjectName("TaskTitle")
        title.setWordWrap(True)
        due = task.due_datetime or task.start_datetime or task.end_datetime or ""
        meta = QLabel(f"Prazo: {due} | Status: {task.status} | Google: {task.sync_status}")
        meta.setObjectName("Muted")
        meta.setWordWrap(True)
        actions = QHBoxLayout()
        sync_button = QPushButton("Sincronizar")
        sync_button.setIcon(icon("calendar"))
        sync_button.setEnabled(self.services.google_calendar.available())
        sync_button.clicked.connect(lambda checked=False, task_id=task.id: self.sync_task(task_id))
        open_button = QPushButton("Abrir evento")
        open_button.setProperty("buttonRole", "toolbar")
        open_button.setEnabled(bool(task.google_calendar_event_id))
        open_button.clicked.connect(lambda checked=False, task_id=task.id: self.open_event(task_id))
        actions.addWidget(sync_button)
        actions.addWidget(open_button)
        actions.addStretch(1)
        layout.addWidget(title)
        layout.addWidget(meta)
        layout.addLayout(actions)
        return row

    def sync_task(self, task_id: int) -> None:
        self.loading = self.window().show_loading("Sincronizando calendario...")
        worker = Worker(self.services.google_calendar.sync_task, task_id)
        self.sync_worker = worker
        worker.signals.finished.connect(lambda _result: self._sync_done())
        worker.signals.failed.connect(self._sync_failed)
        self.thread_pool.start(worker)

    def _sync_done(self) -> None:
        self.sync_worker = None
        self._close_loading()
        self.notice.show_message("Tarefa sincronizada com o Google Calendar.")
        self.refresh()
        self.data_changed.emit()

    def _sync_failed(self, error: str) -> None:
        self.sync_worker = None
        self._close_loading()
        self.notice.show_message(error.splitlines()[-1] if error else "Falha ao sincronizar calendario.")

    def open_event(self, task_id: int) -> None:
        try:
            opened = self.services.google_calendar.open_event(task_id)
        except Exception as exc:
            self.notice.show_message(str(exc))
            return
        if not opened:
            self.notice.show_message("Esta tarefa ainda nao tem evento no Google Calendar.")

    def _clear_tasks(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

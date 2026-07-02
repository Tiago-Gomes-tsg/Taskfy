from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout, QWidget

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class BackupPage(QWidget):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.thread_pool = QThreadPool.globalInstance()
        self.last_backup: Path | None = None
        self.loading = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Backup")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        self.status = QLabel("Backups locais em .zip. Tokens e chaves não entram no arquivo.")
        self.status.setObjectName("Muted")
        root.addWidget(self.status)
        self.target_path = QLineEdit(str(self.services.config.backups_dir))
        self.target_path.setPlaceholderText("Pasta de destino do backup")
        root.addWidget(self.target_path)
        create = QPushButton("Criar backup local")
        create.setObjectName("PrimaryButton")
        create.setIcon(icon("backup"))
        create.clicked.connect(self.create_backup)
        root.addWidget(create)
        self.drive_button = QPushButton("Enviar ultimo backup ao Drive")
        self.drive_button.setIcon(icon("drive"))
        self.drive_button.clicked.connect(self.upload_last_backup)
        root.addWidget(self.drive_button)
        self.history = QTextEdit()
        self.history.setReadOnly(True)
        root.addWidget(self.history, 1)

    def refresh(self) -> None:
        self.drive_button.setEnabled(self.services.google_drive.available() and self.last_backup is not None)
        self.history.clear()
        records = self.services.backup_service.list_history()
        if not records:
            self.history.setText("Nenhum backup criado ainda.")
            return
        for record in records:
            self.history.append(f"{record.created_at} | {record.status} | {record.file_path}")

    def create_backup(self) -> None:
        target = Path(self.target_path.text().strip()) if self.target_path.text().strip() else None
        self.loading = self.window().show_loading("Criando backup local...")
        worker = Worker(self.services.backup_service.create_local_backup, target)
        worker.signals.finished.connect(self._backup_done)
        worker.signals.failed.connect(self._backup_failed)
        self.thread_pool.start(worker)

    def _backup_done(self, path: Path) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.last_backup = path
        self.services.notification_service.backup_completed(str(path))
        self.notice.show_message(f"Backup criado: {path}")
        self.refresh()

    def _backup_failed(self, error: str) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message(f"Falha no backup: {error.splitlines()[-1] if error else 'erro desconhecido'}")

    def upload_last_backup(self) -> None:
        if not self.last_backup:
            self.notice.show_message("Crie um backup local primeiro.")
            return
        self.loading = self.window().show_loading("Enviando backup ao Drive...")
        worker = Worker(self.services.google_drive.upload_backup, self.last_backup)
        worker.signals.finished.connect(lambda _result: self._drive_done())
        worker.signals.failed.connect(self._drive_failed)
        self.thread_pool.start(worker)

    def _drive_done(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message("Backup enviado ao Drive.")

    def _drive_failed(self, error: str) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
        self.notice.show_message(f"Falha no Drive: {error.splitlines()[-1] if error else 'erro desconhecido'}")

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from taskfy.core.backup.backup_service import SAFETY_PREFIX, UPDATE_PREFIX
from taskfy.core.file_validation import is_far
from taskfy.core.time_utils import format_absolute
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    page_layout,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.utils.file_picker import pick_backup_file, pick_folder


class BackupPage(QWidget):
    restore_requested = Signal(object)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.folder = services.config.backups_dir
        self._build()

    def _build(self) -> None:
        root = page_layout(self, "Backup")
        self.folder_label = ElidedLabel("", "Muted")
        self.drive_button = button("Enviar último ao Drive", self.upload_last_backup, "drive")
        create, _layout = card(
            "Guardar uma cópia",
            label(
                "O backup é um arquivo .zip com tarefas, livros, flashcards, músicas, fotos e notas. "
                "Senhas e chaves não entram nele."
            ),
            self.folder_label,
            1,
            row(
                button("Criar backup", self.create_backup, "backup", primary=True),
                button("Mudar pasta", self.choose_folder),
                button("Abrir pasta", self.open_folder),
                self.drive_button,
                1,
            ),
        )
        restore, _layout = card(
            "Voltar a uma cópia",
            label(
                "Substitui os dados atuais pelos dados da cópia. Antes disso o Taskfy guarda uma cópia "
                "do que você tem agora."
            ),
            1,
            row(button("Restaurar de um arquivo", self.choose_restore, "restore"), 1),
        )
        cards = QHBoxLayout()
        cards.setSpacing(12)
        cards.addWidget(create, 3)
        cards.addWidget(restore, 2)
        root.addLayout(cards)
        lists = QHBoxLayout()
        lists.setSpacing(12)
        automatic, self.automatic = scroll_column()
        history, self.history = scroll_column()
        lists.addWidget(card("Cópias automáticas do banco de dados", automatic)[0], 1)
        lists.addWidget(card("Backups criados", history)[0], 1)
        root.addLayout(lists, 1)

    def refresh(self) -> None:
        self.folder_label.setText(f"Pasta: {self.folder}")
        records = self.services.backup_service.list_history()
        self.drive_button.setVisible(self.services.google_drive.available())
        self.drive_button.setEnabled(self._last_backup() is not None)

        clear_layout(self.automatic)
        copies = self.services.backup_service.list_automatic_copies()
        for path in copies:
            stat = path.stat()
            moment = datetime.fromtimestamp(stat.st_mtime)
            kinds = {SAFETY_PREFIX: "antes de restaurar", UPDATE_PREFIX: "antes de uma melhoria"}
            kind = next((text for prefix, text in kinds.items() if path.name.startswith(prefix)), "diária")
            text = f"{moment:%d/%m/%Y %H:%M}, {kind}, {_size(stat.st_size)}"
            restore = button("Restaurar", lambda p=path: self.confirm_restore(p))
            self.automatic.addLayout(row(label(text, "", wrap=False), 1, restore))
        if not copies:
            self.automatic.addWidget(label("O Taskfy guarda uma cópia por dia e mantém as sete mais recentes."))
        self.automatic.addStretch(1)

        clear_layout(self.history)
        for record in records:
            path = Path(record.file_path)
            exists = not is_far(record.file_path) and path.exists()
            info = f"{format_absolute(record.created_at)}, {_size(record.size_bytes)}"
            entry = ElidedLabel(path.name if exists else f"{path.name} (arquivo não encontrado)", "")
            restore = button("Restaurar", lambda p=path: self.confirm_restore(p))
            restore.setEnabled(exists)
            line = row(entry, label(info, wrap=False), restore)
            line.setStretch(0, 1)
            self.history.addLayout(line)
        if not records:
            self.history.addWidget(label("Nenhum backup criado ainda."))
        self.history.addStretch(1)

    def _last_backup(self) -> Path | None:
        records = self.services.backup_service.list_history()
        return next((Path(r.file_path) for r in records if not is_far(r.file_path) and Path(r.file_path).exists()), None)

    def choose_folder(self) -> None:
        if folder := pick_folder(self, "Pasta dos backups", self.folder):
            self.folder = folder
            self.refresh()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def create_backup(self) -> None:
        def done(path: object) -> None:
            self.services.notification_service.backup_completed(str(path))
            toast(self, f"Backup criado: {path.name}")
            self.refresh()

        run_busy(
            self,
            "Criando backup...",
            lambda: self.services.backup_service.create_local_backup(self.folder),
            done,
            "Não foi possível criar o backup.",
        )

    def choose_restore(self) -> None:
        if path := pick_backup_file(self, self.folder):
            self.confirm_restore(path)

    def confirm_restore(self, path: Path) -> None:
        confirm(
            self,
            "Restaurar esta cópia?",
            f"{path.name}\n\nOs dados atuais serão substituídos. Uma cópia deles fica guardada em "
            "“Cópias automáticas”.",
            "Restaurar",
            lambda: self.restore_requested.emit(path),
        )

    def upload_last_backup(self) -> None:
        path = self._last_backup()
        if path:
            run_busy(
                self,
                "Enviando backup ao Drive...",
                lambda: self.services.google_drive.upload_backup(path),
                lambda _result: toast(self, "Backup enviado ao Drive."),
                "Falha ao enviar ao Drive.",
            )


def _size(size: int) -> str:
    if size < 1_000_000:
        return f"{max(1, size // 1000)} KB"
    return f"{size / 1_000_000:.1f} MB".replace(".", ",")

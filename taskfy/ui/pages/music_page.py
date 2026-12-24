from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget

from taskfy.ui.audio_controller import track_title
from taskfy.ui.components.ambient_player import AmbientPlayer
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.widgets import button, confirm, label, page_layout, row, toast
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import audio_files, pick_audio_folder


class MusicPage(QWidget):
    def __init__(self, services, audio_controller=None, parent=None):
        super().__init__(parent)
        self.player = AmbientPlayer(services, controller=audio_controller, extended=True)
        self.controller = self.player.controller
        self.setAcceptDrops(True)
        self._build()
        self.controller.playlist_changed.connect(self.refresh)
        self.controller.track_changed.connect(lambda _label: self._mark_current())

    def _build(self) -> None:
        root = page_layout(
            self,
            "Música",
            button("Adicionar pasta", lambda: self.player.import_tracks(pick_audio_folder(self)), "plus"),
            button("Adicionar músicas", self.player.add_tracks, "plus", primary=True),
        )
        root.addWidget(self.player)
        self.count = label("Fila", "SectionTitle")
        self.queue_buttons = [
            button("Tocar", self.play_selected_item, "play"),
            button("Remover", self.remove_selected, "close"),
            button("Limpar fila", self.confirm_clear, "delete", danger=True),
        ]
        root.addLayout(row(self.count, 1, *self.queue_buttons))
        self.playlist = QListWidget()
        self.playlist.setAccessibleName("Fila de músicas")
        self.playlist.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.playlist.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.playlist.itemActivated.connect(lambda _item: self.play_selected_item())
        # The list is still finishing the move when this arrives, so it is redrawn afterwards.
        self.playlist.model().rowsMoved.connect(
            lambda *_args: QTimer.singleShot(0, self, self.apply_playlist_order)
        )
        root.addWidget(self.playlist, 1)
        self.empty = EmptyState(
            "Nenhuma música na fila",
            "Escolha arquivos ou arraste músicas e pastas para cá. O Taskfy guarda uma cópia, "
            "e os originais não mudam.",
        )
        root.addWidget(self.empty, 1)

    def refresh(self) -> None:
        selected = self.playlist.currentRow()
        paths = self.controller.playlist_paths()
        self.playlist.clear()
        for path in paths:
            item = QListWidgetItem(track_title(path))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.playlist.addItem(item)
        self.playlist.setCurrentRow(min(selected, len(paths) - 1))
        self.count.setText(f"Fila  {len(paths)}" if paths else "Fila")
        self.playlist.setVisible(bool(paths))
        self.empty.setVisible(not paths)
        for item in self.queue_buttons:
            item.setVisible(bool(paths))
        self._mark_current()

    def _mark_current(self) -> None:
        for index in range(self.playlist.count()):
            item = self.playlist.item(index)
            current = index == self.controller.index
            font = item.font()
            font.setBold(current)
            item.setFont(font)
            item.setIcon(icon("music") if current else QIcon())

    def apply_playlist_order(self) -> None:
        items = [self.playlist.item(index) for index in range(self.playlist.count())]
        self.controller.reorder_playlist([Path(item.data(Qt.ItemDataRole.UserRole)) for item in items])

    def play_selected_item(self) -> None:
        selected = self.playlist.currentRow()
        self.controller.play_index(selected if selected >= 0 else self.controller.index)

    def remove_selected(self) -> None:
        selected = self.playlist.currentRow()
        if selected < 0:
            toast(self, "Selecione uma música para remover.")
            return
        self.controller.remove_track(selected)
        toast(self, "Música removida. A cópia do Taskfy foi para a Lixeira do computador.")

    def confirm_clear(self) -> None:
        confirm(
            self,
            "Limpar a fila?",
            "As cópias guardadas pelo Taskfy vão para a Lixeira do computador. Os arquivos originais não mudam.",
            "Limpar fila",
            self.controller.clear_playlist,
        )

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        self.player.import_tracks(audio_files(paths))

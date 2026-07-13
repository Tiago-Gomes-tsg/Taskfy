from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.ambient_player import AmbientPlayer
from taskfy.ui.components.inline_notice import InlineNotice


class MusicPage(QWidget):
    data_changed = None

    def __init__(self, services, audio_controller=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.audio_controller = audio_controller
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        title = QLabel("Musica")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        self.player = AmbientPlayer(self.services, controller=self.audio_controller, extended=True)
        self.player.controller.playlist_changed.connect(self.refresh)
        root.addWidget(self.player)
        self.playlist = QListWidget()
        self.playlist.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.playlist.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.playlist.itemDoubleClicked.connect(self.play_selected_item)
        self.playlist.model().rowsMoved.connect(lambda *_args: self.apply_playlist_order())
        root.addWidget(QLabel("Fila local"))
        root.addWidget(self.playlist, 1)
        actions = QHBoxLayout()
        play = QPushButton("Tocar")
        play.clicked.connect(self.play_selected_item)
        remove = QPushButton("Remover")
        remove.setProperty("buttonRole", "danger")
        remove.clicked.connect(self.remove_selected)
        clear = QPushButton("Limpar fila")
        clear.setProperty("buttonRole", "danger")
        clear.clicked.connect(self.clear_playlist)
        actions.addWidget(play)
        actions.addWidget(remove)
        actions.addWidget(clear)
        actions.addStretch(1)
        root.addLayout(actions)
        refresh = QPushButton("Atualizar fila")
        refresh.clicked.connect(self.refresh)
        root.addWidget(refresh)

    def refresh(self) -> None:
        self.playlist.blockSignals(True)
        self.playlist.clear()
        for index, path in enumerate(self.player.controller.playlist_paths(), start=1):
            item = QListWidgetItem(f"{index}. {path.name}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.playlist.addItem(item)
        self.playlist.blockSignals(False)
        if self.playlist.count() == 0:
            self.notice.show_message("Importe musicas locais no player. O Taskfy nao baixa musicas comerciais.")

    def apply_playlist_order(self) -> None:
        paths = []
        for index in range(self.playlist.count()):
            item = self.playlist.item(index)
            if item:
                paths.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        self.player.controller.reorder_playlist(paths)

    def play_selected_item(self) -> None:
        row = self.playlist.currentRow()
        if row >= 0:
            self.player.controller.play_index(row)

    def remove_selected(self) -> None:
        row = self.playlist.currentRow()
        if row < 0:
            self.notice.show_message("Selecione uma musica para remover da fila.")
            return
        self.player.controller.remove_track(row)
        self.notice.show_message("Musica removida da fila.")

    def clear_playlist(self) -> None:
        self.player.controller.clear_playlist()
        self.notice.show_message("Fila de musicas limpa.")

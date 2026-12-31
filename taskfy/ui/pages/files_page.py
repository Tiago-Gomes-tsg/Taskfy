from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHeaderView,
    QLineEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.link.library import LibraryItem
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.widgets import button, label, last_line, page_layout, row, toast
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

logger = logging.getLogger(__name__)

KINDS = (
    ("Todos os tipos", ""),
    ("Livros e PDF", "book"),
    ("Músicas", "music"),
    ("Vídeos", "video"),
    ("Imagens", "image"),
    ("Documentos", "document"),
    ("Outros", "other"),
)
KIND_NAMES = {
    "book": "Livro",
    "music": "Música",
    "video": "Vídeo",
    "image": "Imagem",
    "document": "Documento",
    "other": "Outro",
}
# What a browser shows without downloading the whole file first.
VIEWABLE = {
    ".pdf",
    ".txt",
    ".mp3",
    ".m4a",
    ".ogg",
    ".opus",
    ".wav",
    ".flac",
    ".aac",
    ".mp4",
    ".webm",
    ".m4v",
}
VIEWABLE |= {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class FilesPage(QWidget):
    progress_changed = Signal(int)

    def __init__(self, services, audio_controller, parent=None):
        super().__init__(parent)
        self.services = services
        self.link = services.link
        self.audio_controller = audio_controller
        self.items: list[LibraryItem] = []
        self._names: dict[str, str] = {}
        self._cancelled = False
        self._downloading = False
        self._request = 0

        root = page_layout(self, "Arquivos", button("Atualizar", self.update_now, "restore"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar em todos os aparelhos")
        self.search.setClearButtonEnabled(True)
        self.kind = QComboBox()
        for text, value in KINDS:
            self.kind.addItem(text, value)
        self.place = QComboBox()
        self.kind.setAccessibleName("Tipo de arquivo")
        self.place.setAccessibleName("Aparelho")
        filters = row(self.search, self.kind, self.place)
        filters.setStretch(0, 1)
        root.addLayout(filters)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Nome", "Tipo", "Tamanho", "Onde está"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Arquivos dos meus aparelhos")
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 100), (2, 90), (3, 300)):
            self.table.setColumnWidth(column, width)
        self.table.itemSelectionChanged.connect(self._show_actions)
        self.table.itemActivated.connect(lambda _item: self.default_action())
        root.addWidget(self.table, 1)
        self.empty = EmptyState(
            "Nenhum arquivo por aqui",
            "Conecte outro aparelho ou adicione pastas em Aparelhos. Cada arquivo mostra onde está.",
        )
        root.addWidget(self.empty, 1)

        self.detail = label()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(180)
        self.progress.setAccessibleName("Progresso do download")
        self.cancel_button = button("Cancelar", self.cancel, "close")
        self.open_button = button("Abrir", self.open_here, "right")
        self.folder_button = button("Abrir pasta", self.open_folder, "folder")
        self.stream_button = button("Usar de lá", self.use_from_there, "play")
        self.download_button = button(
            "Baixar para este computador", self.download, "download", primary=True
        )
        actions = row(
            self.detail,
            self.progress,
            self.cancel_button,
            self.folder_button,
            self.open_button,
            self.stream_button,
            self.download_button,
        )
        actions.setStretch(0, 1)
        root.addLayout(actions)

        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(200)
        self._typing.timeout.connect(self.load)
        self.search.textChanged.connect(lambda _text: self._typing.start())
        self.kind.currentIndexChanged.connect(lambda _index: self.load())
        self.place.currentIndexChanged.connect(lambda _index: self.load())
        self.progress_changed.connect(self.progress.setValue)
        self._show_actions()

    def refresh(self) -> None:
        devices = self.link.devices()
        self._names = {self.link.device_id: "Este computador"} | {
            d.device_id: d.name for d in devices
        }
        chosen = self.place.currentData()
        self.place.blockSignals(True)
        self.place.clear()
        self.place.addItem("Todos os aparelhos", "")
        for device_id, name in self._names.items():
            self.place.addItem(name, device_id)
        self.place.setCurrentIndex(max(0, self.place.findData(chosen)))
        self.place.blockSignals(False)
        self.load()

    def update_now(self) -> None:
        if self.link.running():
            self.link.refresh_soon(files=True)
            toast(self, "Procurando novidades nos seus aparelhos.")
            return

        def scanned(_result) -> None:
            self.load()

        run_in_background(self, self.link.scan_library, scanned)

    def load(self) -> None:
        self._request += 1
        number = self._request
        search, kind, place = self.search.text(), self.kind.currentData(), self.place.currentData()

        def find() -> list[LibraryItem]:
            items = self.link.library.items(search=search, kind=kind)
            return [item for item in items if not place or item.copy_on(place)]

        def show(items: list[LibraryItem]) -> None:
            if number == self._request:
                self._show(items)

        run_in_background(
            self, find, show, lambda error: logger.warning("Falha ao listar arquivos: %s", error)
        )

    def _show(self, items: list[LibraryItem]) -> None:
        selected = self.current()
        self.items = items
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(items))
        for index, item in enumerate(items):
            for column, text in enumerate(
                (item.title, KIND_NAMES[item.kind], format_size(item.size), self.places(item))
            ):
                cell = QTableWidgetItem(text)
                cell.setToolTip(plain_tip(item.name if column == 0 else text))
                if column == 2:
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(index, column, cell)
            if selected and item.sha256 == selected.sha256:
                self.table.selectRow(index)
        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)
        self.table.setVisible(bool(items))
        self.empty.setVisible(not items)
        self._show_actions()

    def places(self, item: LibraryItem) -> str:
        ids = dict.fromkeys(copy.device_id for copy in item.copies)
        return ", ".join(self._names.get(device_id, "Outro aparelho") for device_id in ids)

    def current(self) -> LibraryItem | None:
        rows = self.table.selectionModel().selectedRows()
        return self.items[rows[0].row()] if rows and rows[0].row() < len(self.items) else None

    def _show_actions(self) -> None:
        item = self.current()
        here = bool(item and item.copy_on(self.link.device_id))
        away = bool(item) and not here
        online = away and any(self.link.online(copy.device_id) for copy in item.copies)
        self.progress.setVisible(self._downloading)
        self.cancel_button.setVisible(self._downloading)
        self.open_button.setVisible(here and item.kind != "other")
        self.folder_button.setVisible(here)
        self.stream_button.setVisible(away and Path(item.name).suffix.lower() in VIEWABLE)
        self.download_button.setVisible(away and not self._downloading)
        self.stream_button.setEnabled(online)
        self.download_button.setEnabled(online)
        if self._downloading:
            self.detail.setText("Baixando...")
        elif away and not online:
            self.detail.setText(f"Ligue {self.places(item)} para usar ou baixar este arquivo.")
        elif here:
            self.detail.setText("Este arquivo está neste computador.")
        else:
            self.detail.setText(f"Está em: {self.places(item)}." if item else "")

    def default_action(self) -> None:
        for choice in (self.open_button, self.stream_button, self.download_button):
            if choice.isVisible() and choice.isEnabled():
                choice.click()
                return

    def _own_path(self) -> Path | None:
        item = self.current()
        copy = item.copy_on(self.link.device_id) if item else None
        if copy and Path(copy.path).exists():
            return Path(copy.path)
        toast(self, "O arquivo não está mais nesta pasta.")
        return None

    def open_here(self) -> None:
        if path := self._own_path():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_folder(self) -> None:
        if path := self._own_path():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    def use_from_there(self) -> None:
        item = self.current()
        if not item:
            return
        try:
            url = self.link.stream_url(item.sha256)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        QDesktopServices.openUrl(QUrl(url, QUrl.ParsingMode.StrictMode))

    def cancel(self) -> None:
        self._cancelled = True

    def download(self) -> None:
        item = self.current()
        if not item or self._downloading:
            return
        self._cancelled, self._downloading = False, True
        self.progress.setValue(0)
        self._show_actions()

        def work() -> Path:
            return self.link.download(
                item.sha256,
                lambda done, size: self.progress_changed.emit(done * 1000 // max(1, size)),
                lambda: self._cancelled,
            )

        def finish(message: str) -> None:
            self._downloading = False
            toast(self, message)
            self.link.refresh_soon(files=True)
            self._show_actions()

        run_in_background(
            self,
            work,
            lambda path: finish(self._keep(item, path)),
            lambda error: finish(last_line(error, "O download não terminou.")),
        )

    def _keep(self, item: LibraryItem, path: Path) -> str:
        """Books go to the shelf and songs to the music queue, which have their own folders."""
        try:
            if item.kind == "book":
                self.services.book_service.import_book(path, copy_file=True)
                path.unlink()
                return f"{item.title} está na Estante."
            if item.kind == "music":
                tracks = self.audio_controller.import_files([path])[0]
                if tracks:
                    path.unlink()
                    return f"{item.title} está na fila de Música."
        except (TaskfyError, OSError) as exc:
            logger.info("Arquivo mantido na pasta de baixados: %s", exc)
        return f"{item.title} foi baixado."


def format_size(size: int) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit != "MB" else f"{size:.1f} MB".replace(".", ",")
        size /= 1000
    return f"{size:.1f} GB".replace(".", ",")

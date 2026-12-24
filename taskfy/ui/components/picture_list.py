from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt, QThreadPool
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem

from taskfy.integrations.catalogs import client
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.worker import run_in_background

KEY = Qt.ItemDataRole.UserRole
MAX_PICTURE = 6_000_000
KEPT = 400


@dataclass(frozen=True, slots=True)
class Entry:
    key: str
    text: str
    picture: Path | str | None = None  # A file, or an address of the internet.
    tip: str = ""
    strong: bool = False


class PictureList(QListWidget):
    """Items with a picture, in a grid or one per line. Pictures are read in the background, once each."""

    def __init__(self, name: str, picture: QSize, *, grid: bool, placeholder: str, parent=None):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setIconSize(picture)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        if grid:
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setMovement(QListView.Movement.Static)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setGridSize(QSize(picture.width() + 26, picture.height() + 46))
        else:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._grid = grid
        self._placeholder = placeholder
        self._pictures: dict[Path | str, QIcon] = {}
        self._asked: set[Path | str] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

    def set_entries(self, entries: Iterable[Entry]) -> None:
        chosen, place = self.current_key(), self.verticalScrollBar().value()
        self.blockSignals(True)
        self.clear()
        self._sources: dict[Path | str, list[QListWidgetItem]] = {}
        blank = self._blank()
        for entry in entries:
            item = QListWidgetItem(self._pictures.get(entry.picture, blank), entry.text)
            item.setData(KEY, entry.key)
            item.setToolTip(entry.tip or entry.text)
            if self._grid:
                item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
                item.setSizeHint(self.gridSize())
            if entry.strong:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            self.addItem(item)
            if entry.key == chosen:
                self.setCurrentItem(item)
            if entry.picture and entry.picture not in self._pictures:
                self._sources.setdefault(entry.picture, []).append(item)
        self.blockSignals(False)
        self.verticalScrollBar().setValue(place)
        for source in self._sources:
            self._read(source)

    def current_key(self) -> str:
        item = self.currentItem()
        return str(item.data(KEY)) if item else ""

    def select(self, key: str) -> None:
        for index in range(self.count()):
            if self.item(index).data(KEY) == key:
                self.setCurrentRow(index)

    def _blank(self) -> QIcon:
        ratio = self.devicePixelRatioF()
        size = self.iconSize()
        pixmap = QPixmap(size * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(QColor(theme.color("surface_3")))
        side = min(32, size.height() // 2)
        painter = QPainter(pixmap)
        icon(self._placeholder, "muted").paint(
            painter, (size.width() - side) // 2, (size.height() - side) // 2, side, side
        )
        painter.end()
        return _plain(pixmap)

    def _read(self, source: Path | str) -> None:
        if source in self._asked:
            return
        self._asked.add(source)
        size = self.iconSize() * self.devicePixelRatioF()

        def ready(image: object) -> None:
            self._asked.discard(source)
            if image.isNull():
                return
            if len(self._pictures) >= KEPT:
                self._pictures.clear()
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(self.devicePixelRatioF())
            self._pictures[source] = _plain(pixmap)
            for item in self._sources.pop(source, []):
                item.setIcon(self._pictures[source])

        run_in_background(
            self, lambda: _picture(source, size), ready, lambda _error: self._asked.discard(source), pool=self._pool
        )


def _plain(pixmap: QPixmap) -> QIcon:
    """Qt would paint the chosen picture with the colour of the selection."""
    found = QIcon(pixmap)
    found.addPixmap(pixmap, QIcon.Mode.Selected)
    return found


def _picture(source: Path | str, size: QSize) -> QImage:
    """Fills the size, cutting what is left over. Of an animation, only the first picture."""
    if isinstance(source, Path):
        reader = QImageReader(str(source))
    else:
        content = QByteArray(client.get(source, limit=MAX_PICTURE)[0])
        buffer = QBuffer(content)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    full = reader.size()
    if full.isValid():
        reader.setScaledSize(full.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    image = reader.read()
    if image.isNull():
        return image
    image = image.scaled(
        size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
    )
    return image.copy(
        (image.width() - size.width()) // 2, (image.height() - size.height()) // 2, size.width(), size.height()
    )

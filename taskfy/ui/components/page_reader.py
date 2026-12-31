from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QScrollArea, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Book
from taskfy.core.services.reading_service import has_chapters
from taskfy.ui.components.widgets import button, label, last_line, row, toast
from taskfy.ui.image_utils import read_image
from taskfy.ui.utils.worker import run_in_background

CACHED_PAGES = 6
RIGHT_TO_LEFT = "reading.right_to_left"
WHOLE_PAGE = "reading.whole_page"


class PageReader(QWidget):
    """Shows a comic one page at a time, from a CBZ or from a repository."""

    progress_changed = Signal(object)  # the updated Book
    expand_requested = Signal()
    chapter_opened = Signal(int)  # the next chapter, already on the shelf

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.reading_service
        self.settings = services.settings_service
        self.book: Book | None = None
        self.index = 0
        self.count = 0
        self._opened = 0  # changes with each book, so late answers of the previous one are ignored
        self._images: dict[int, QImage] = {}
        self._loading: set[int] = set()
        self._resize = QTimer(self)
        self._resize.setSingleShot(True)
        self._resize.setInterval(40)
        self._resize.timeout.connect(self._fit)
        self._build()

    def _build(self) -> None:
        self.page_label = QLabel()
        self.page_label.setWordWrap(True)
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.page_label)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.scroll.setAccessibleName("Página")
        self.scroll.installEventFilter(self)
        self.scroll.viewport().installEventFilter(self)
        self.retry = button("Tentar de novo", self._show, "restore")
        self.left = button("", lambda: self.turn(1 if self.reversed.isChecked() else -1), "left")
        self.right = button("", lambda: self.turn(-1 if self.reversed.isChecked() else 1), "right")
        self.next_chapter = button("Próximo capítulo", self._open_next, "right", primary=True)
        self.position = label("", "Badge", wrap=False)
        self.fit = QComboBox()
        self.fit.addItem("Largura da tela", False)
        self.fit.addItem("Página inteira", True)
        self.fit.setCurrentIndex(int(self.settings.get_bool(WHOLE_PAGE)))
        self.fit.currentIndexChanged.connect(self._change_fit)
        self.reversed = QCheckBox("Direita para esquerda")
        self.reversed.setToolTip("Ordem dos mangás japoneses. Inverte as setas e os cliques na página.")
        self.reversed.setChecked(self.settings.get_bool(RIGHT_TO_LEFT))
        self.reversed.toggled.connect(self._change_direction)
        self.expand = button("", self.expand_requested.emit, "sidebar", tooltip="Aumentar ou reduzir o leitor")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.scroll, 1)
        layout.addWidget(self.retry, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(
            row(self.left, self.position, self.right, self.next_chapter, 1, self.reversed, self.fit, self.expand)
        )
        self._name_arrows()
        self.close_book()

    def close_book(self) -> None:
        self._opened += 1
        self.book = None
        self.count = 0
        self._images.clear()
        self._loading.clear()
        self.page_label.clear()
        self.retry.hide()
        self._update_controls()

    def open_book(self, book: Book) -> None:
        self.close_book()
        self.book = book
        opened = self._opened
        self.page_label.setText("Abrindo...")

        def ready(source) -> None:
            if opened != self._opened:
                return
            self.index, self.count = source.page_index, source.page_count
            self._show()
            self.scroll.setFocus()

        def failed(error: str) -> None:
            if opened == self._opened:
                self.page_label.setText(last_line(error, "Não foi possível abrir."))

        run_in_background(self, lambda: self.service.pages(book), ready, failed)

    def _open_next(self) -> None:
        opened, book = self._opened, self.book
        self.next_chapter.setEnabled(False)

        def ready(following: Book | None) -> None:
            if opened != self._opened:
                return
            self.next_chapter.setEnabled(True)
            if following:
                self.chapter_opened.emit(following.id)
            else:
                toast(self, "Este é o último capítulo.")

        def failed(error: str) -> None:
            if opened == self._opened:
                self.next_chapter.setEnabled(True)
                toast(self, last_line(error, "Não foi possível abrir o próximo capítulo."))

        run_in_background(self, lambda: self.service.read_next(book), ready, failed)

    def turn(self, step: int) -> None:
        self.go_to(self.index + step)

    def go_to(self, index: int) -> None:
        if self.book and 0 <= index < self.count and index != self.index:
            self.index = index
            self._show()

    def _show(self) -> None:
        self.retry.hide()
        self._update_controls()
        if self.index in self._images:
            try:
                updated = self.service.save_page(self.book, self.index, self.count)
            except TaskfyError as exc:  # the book was deleted, or a backup was restored
                self.close_book()
                self.page_label.setText(str(exc))
                return
            self._fit()
            self.scroll.verticalScrollBar().setValue(0)
            self.progress_changed.emit(updated)
            if self.index + 1 < self.count:
                self._load(self.index + 1)
            return
        self.page_label.setPixmap(QPixmap())
        self.page_label.setText("Carregando página...")
        self._load(self.index)

    def _load(self, index: int) -> None:
        if index in self._images or index in self._loading:
            return
        self._loading.add(index)
        opened, book = self._opened, self.book

        def read() -> QImage:
            image = read_image(self.service.page(book, index))
            if image.isNull():
                raise ValueError("Esta página não é uma imagem que o Taskfy consiga abrir.")
            return image

        def ready(image: QImage) -> None:
            if opened != self._opened:
                return
            self._loading.discard(index)
            self._images[index] = image
            while len(self._images) > CACHED_PAGES:
                del self._images[max(self._images, key=lambda other: abs(other - self.index))]
            if index == self.index:
                self._show()

        def failed(error: str) -> None:
            if opened != self._opened:
                return
            self._loading.discard(index)
            if index == self.index:
                self.page_label.setText(last_line(error, "Não foi possível abrir esta página."))
                self.retry.show()

        run_in_background(self, read, ready, failed)

    def _fit(self) -> None:
        image = self._images.get(self.index)
        if image is None:
            return
        ratio = self.devicePixelRatioF()
        area = self.scroll.viewport().size() * ratio
        if self.fit.currentData():
            size = image.size().scaled(area, Qt.AspectRatioMode.KeepAspectRatio)
        else:
            width = min(area.width(), round(1100 * ratio))
            size = image.size().scaled(width, 100_000, Qt.AspectRatioMode.KeepAspectRatio)
        pixmap = QPixmap.fromImage(
            image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        pixmap.setDevicePixelRatio(ratio)
        self.page_label.setPixmap(pixmap)

    def _update_controls(self) -> None:
        self.position.setText(f"{self.index + 1} de {self.count}" if self.count else "–")
        first, last = self.index <= 0, self.index >= self.count - 1
        self.next_chapter.setVisible(bool(self.book and self.count and last and has_chapters(self.book)))
        self.next_chapter.setEnabled(True)
        backwards = self.reversed.isChecked()
        self.left.setEnabled(bool(self.count) and not (last if backwards else first))
        self.right.setEnabled(bool(self.count) and not (first if backwards else last))

    def _change_fit(self, _index: int) -> None:
        self.settings.set_bool(WHOLE_PAGE, self.fit.currentData())
        self._fit()

    def _change_direction(self, checked: bool) -> None:
        self.settings.set_bool(RIGHT_TO_LEFT, checked)
        self._name_arrows()
        self._update_controls()

    def _name_arrows(self) -> None:
        names = ["Página anterior", "Próxima página"]
        if self.reversed.isChecked():
            names.reverse()
        for arrow, name in zip((self.left, self.right), names, strict=True):
            arrow.setToolTip(name)
            arrow.setAccessibleName(name)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.scroll.viewport():
            if event.type() == QEvent.Type.Resize:
                self._resize.start()
            elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._clicked(event.position().toPoint())
        elif event.type() == QEvent.Type.KeyPress and self._key(event.key()):
            return True
        return super().eventFilter(watched, event)

    def _clicked(self, point: QPoint) -> None:
        third = self.scroll.viewport().width() / 3
        if point.x() < third:
            self.left.click()
        elif point.x() > third * 2:
            self.right.click()

    def _key(self, key: int) -> bool:
        if key == Qt.Key.Key_Left:
            self.left.click()
        elif key == Qt.Key.Key_Right:
            self.right.click()
        elif key == Qt.Key.Key_Home:
            self.go_to(0)
        elif key == Qt.Key.Key_End:
            self.go_to(self.count - 1)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_PageDown):
            # Scroll down first, and turn the page at its end.
            bar = self.scroll.verticalScrollBar()
            if bar.value() < bar.maximum():
                bar.setValue(bar.value() + round(bar.pageStep() * 0.9))
            else:
                self.turn(1)
        else:
            return False
        return True

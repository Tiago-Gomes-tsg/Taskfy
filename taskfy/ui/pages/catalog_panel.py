from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs.extension_engine import SERVER
from taskfy.integrations.catalogs.feed import ExtensionRepositoryLink
from taskfy.integrations.catalogs.model import Download, Entry, Feed
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.extension_list import RISK, ExtensionList
from taskfy.ui.components.form_dialog import Field, FormDialog
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    last_line,
    open_modal,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.image_utils import read_image
from taskfy.ui.utils.worker import run_in_background

COVER_SIZE = (50, 70)


@dataclass(frozen=True)
class Place:
    """A page of the catalog. `search` is the text typed by the user, when it is a search."""

    title: str
    url: str = ""
    search: str = ""
    ready: bool = False  # the catalogs that come with Taskfy
    extensions: bool = False  # what can be installed, in place of titles


SHOWN_AT_ONCE = 100


class CatalogPanel(QWidget):
    """Browse the repositories, search them and send titles to the shelf."""

    read_requested = Signal(int)
    shelf_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.reading_service
        self.trail: list[Place] = []
        self._search_url = ""
        self._next_url = ""
        self._visit = 0  # changes with each page, so late answers of the previous one are ignored
        self._loaded_repository: int | None = None
        self._downloading: dict[tuple[str, str], int] = {}  # percentage of each download
        # Covers are many and slow, and must not hold back the pages being read.
        self._cover_pool = QThreadPool(self)
        self._cover_pool.setMaxThreadCount(3)
        self._build()

    def _build(self) -> None:
        self.repositories = QComboBox()
        self.repositories.setMinimumWidth(220)
        self.repositories.setAccessibleName("Repositório")
        self.repositories.currentIndexChanged.connect(lambda _index: self._open_repository())
        self.remove_button = button("", self.confirm_remove, "delete", tooltip="Remover este repositório")
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar neste repositório e teclar Enter")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMaxLength(200)
        self.search_input.returnPressed.connect(self.search)
        add = button("Adicionar repositório", self.add_repository, "plus", primary=True)
        self.ready_button = button("Catálogos prontos", self.show_ready, "book")
        self.extensions_button = button("Extensões", self.show_extensions, "settings")
        self.extensions_button.hide()
        self.tools = row(
            self.repositories, self.remove_button, self.search_input, self.extensions_button, self.ready_button, add
        )
        self.tools.setStretch(2, 1)
        self.tools.setAlignment(add, Qt.AlignmentFlag.AlignRight)
        self.back_button = button("", self.go_back, "left", tooltip="Voltar")
        self.place_label = ElidedLabel("", "SectionTitle")
        place = row(self.back_button, self.place_label)
        place.setStretch(1, 1)
        self.scroll, self.items = scroll_column()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(self.tools)
        layout.addLayout(place)
        layout.addWidget(self.scroll, 1)

    # Repositories

    def refresh(self) -> None:
        """Reload the list of repositories. The open page stays, unless its repository is gone."""
        found = self.service.list_repositories()
        self.repositories.blockSignals(True)
        self.repositories.clear()
        for repository in found:
            self.repositories.addItem(icon("book"), repository.name, repository.id)
        self.repositories.setCurrentIndex(max(0, self.repositories.findData(self._loaded_repository)))
        self.repositories.blockSignals(False)
        for widget in (self.repositories, self.remove_button, self.search_input, self.ready_button):
            widget.setVisible(bool(found))
        if not found:
            self._leave()
            self.extensions_button.hide()
            self._loaded_repository = None
            self.trail = [Place("Nenhum repositório ainda", ready=True)]
            self._load()
        elif self.repositories.currentData() != self._loaded_repository:
            self._open_repository()

    def show_ready(self) -> None:
        if not self.trail[-1].ready:
            self.trail.append(Place("Catálogos prontos", ready=True))
            self._load()

    def show_extensions(self) -> None:
        if not self.trail[-1].extensions:
            self.trail.append(Place("Extensões", extensions=True))
            self._load()

    def _show_extensions(self) -> None:
        found = ExtensionList(self.service.extensions)
        found.add_requested.connect(self.add_repository)
        self.items.addWidget(found)
        self.items.addStretch(1)

    def _show_suggestions(self) -> None:
        missing = self.service.missing_suggestions()
        self.items.addWidget(
            label(
                "Um repositório é um catálogo de livros ou mangás na internet ou na sua rede. O Taskfy abre "
                "endereços OPDS, usados por servidores como Komga, Kavita e Calibre. "
                + (
                    "Estes catálogos têm só obras livres ou liberadas pelos autores:"
                    if missing
                    else "Todos os catálogos prontos já estão na sua lista."
                )
            )
        )
        for name, url, description in missing:
            frame, layout = _entry_frame()
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(ElidedLabel(name, "TaskTitle"))
            texts.addWidget(ElidedLabel(description, "Muted"))
            layout.addLayout(texts, 1)
            add = button("Adicionar", lambda: None, "plus")
            add.clicked.connect(lambda _checked=False, n=name, u=url, b=add: self._add_suggestion(n, u, b))
            layout.addWidget(add)
            self.items.addWidget(frame)
        self.items.addStretch(1)

    def _add_suggestion(self, name: str, url: str, source: QPushButton) -> None:
        source.setEnabled(False)
        source.setText("Adicionando...")

        def failed(error: str) -> None:
            toast(self, last_line(error, "Não foi possível adicionar."))
            if isValid(source):
                source.setEnabled(True)
                source.setText("Adicionar")

        run_in_background(self, lambda: self.service.add_repository(url, name), self._added, failed)

    def add_repository(self) -> None:
        dialog = FormDialog(
            "Adicionar repositório",
            [
                Field("url", "Endereço", "", limit=2000, hint="Link OPDS ou de repositório do Mihon"),
                Field("name", "Nome", "", limit=80, hint="Opcional"),
                Field("username", "Usuário", "", hint="Só se o servidor pedir"),
                Field("password", "Senha", "", hint="Só se o servidor pedir"),
            ],
            "Adicionar",
        )
        dialog.inputs["password"].setEchoMode(QLineEdit.EchoMode.Password)
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def submit() -> None:
            values = dialog.values()
            dialog.setEnabled(False)

            def add():
                try:
                    return self.service.add_repository(**values)
                except ExtensionRepositoryLink:
                    return None

            def added(repository) -> None:
                if isValid(overlay):
                    overlay.close()
                if repository:
                    self._added(repository)
                else:
                    self.confirm_extensions(values["url"])

            def failed(error: str) -> None:
                if isValid(dialog):
                    dialog.setEnabled(True)
                    dialog.notice.show_message(last_line(error, "Não foi possível adicionar."), timeout_ms=0)

            run_in_background(self, add, added, failed)

        dialog.submitted.connect(submit)

    # Repositories of extensions

    def confirm_extensions(self, link: str) -> None:
        extensions = self.service.extensions
        ready = extensions.ready()
        program = "" if ready else (
            f"\n\nPara usar extensões, o Taskfy precisa baixar o Suwayomi, um programa gratuito e de código aberto "
            f"({round(SERVER.size / 1e6)} MB, em {extensions.folder()}). Ele só responde a este computador e fecha sozinho."
        )
        confirm(
            self, "Adicionar repositório de extensões?", f"{link.strip()}\n\n{RISK}{program}",
            "Adicionar" if ready else "Baixar e adicionar", lambda: self._add_extensions(link), destructive=False,
        )  # fmt: skip

    def _add_extensions(self, link: str) -> None:
        extensions = self.service.extensions
        notice = label("Preparando o leitor de extensões...")
        cancel = button("Cancelar", extensions.engine.cancel_install, "stop")
        cancel.hide()
        self._leave()
        self.trail = [Place("Adicionando repositório")]
        self.back_button.hide()
        self.place_label.setText(self.trail[-1].title)
        self.items.addWidget(notice)
        self.items.addLayout(row(cancel, 1))
        self.items.addStretch(1)

        def tell() -> None:
            percent = extensions.engine.progress
            cancel.setVisible(percent is not None)
            notice.setText(
                "Abrindo o leitor de extensões e lendo o repositório. Na primeira vez leva alguns segundos."
                if percent is None else f"Baixando o leitor de extensões: {percent}%"
            )  # fmt: skip

        timer = QTimer(notice)
        timer.setInterval(400)
        timer.timeout.connect(tell)
        timer.start()

        def add():
            if not extensions.ready() and not extensions.install():
                raise ValidationError("O download foi cancelado.")
            return self.service.add_extension_store(link)

        def added(result) -> None:
            repository, name = result
            self._loaded_repository = None
            self.refresh()
            self.repositories.setCurrentIndex(self.repositories.findData(repository.id))
            self.show_extensions()
            toast(self, f"Repositório adicionado: {name}")

        def failed(error: str) -> None:
            self._loaded_repository = None
            self.refresh()
            toast(self, last_line(error, "Não foi possível adicionar."))

        run_in_background(self, add, added, failed)

    def _added(self, repository) -> None:
        self._loaded_repository = None
        self.refresh()
        self.repositories.setCurrentIndex(self.repositories.findData(repository.id))
        toast(self, f"Repositório adicionado: {repository.name}")

    def confirm_remove(self) -> None:
        repository_id, name = self.repositories.currentData(), self.repositories.currentText()

        def remove() -> None:
            run_in_background(
                self, lambda: self.service.remove_repository(repository_id), removed,
                lambda error: toast(self, last_line(error, "Não foi possível remover. Espere um pouco e tente de novo.")),
            )  # fmt: skip

        def removed(_none) -> None:
            self.refresh()
            toast(self, "Repositório removido.")

        text = "O que você já baixou continua na estante. Títulos lidos online de um servidor com senha deixam de abrir."
        if self.service.is_extensions(repository_id):
            text = (
                "Os links, as extensões instaladas e o leitor de extensões são apagados deste computador. Os capítulos "
                "que estão na estante deixam de abrir."
            )
        confirm(
            self,
            "Remover repositório?",
            f"{name}\n\n{text}",
            "Remover repositório",
            remove,
        )

    # Pages of the catalog

    def _open_repository(self) -> None:
        self._loaded_repository = self.repositories.currentData()
        self.extensions_button.setVisible(self.service.is_extensions(self._loaded_repository))
        self._search_url = ""
        self.search_input.clear()
        self.trail = [Place(self.repositories.currentText())]
        self._load()

    def search(self) -> None:
        text = self.search_input.text().strip()
        if not text:
            return
        if not self._search_url:
            toast(self, "Este repositório não oferece busca.")
            return
        # A new search replaces the previous one instead of piling up.
        if self.trail[-1].search:
            self.trail.pop()
        self.trail.append(Place(f"Busca: {text}", self._search_url, text))
        self._load()

    def go_back(self) -> None:
        if len(self.trail) > 1:
            self.trail.pop()
            self._load()

    def _enter(self, entry: Entry) -> None:
        self.trail.append(Place(entry.title, entry.feed_url))
        self._load()

    def _leave(self) -> None:
        self._visit += 1
        self._next_url = ""
        clear_layout(self.items)

    def _load(self) -> None:
        self._leave()
        visit, repository_id, place = self._visit, self._loaded_repository, self.trail[-1]
        self.back_button.setVisible(len(self.trail) > 1)
        self.place_label.setText(place.title)
        if place.ready:
            self._show_suggestions()
            return
        if place.extensions:
            self._show_extensions()
            return
        self.items.addWidget(label("Carregando..."))
        self.items.addStretch(1)

        def read() -> tuple[Feed, dict]:
            if place.search:
                feed = self.service.search(repository_id, place.url, place.search)
            else:
                feed = self.service.open_feed(repository_id, place.url)
            return feed, self.service.saved_books(repository_id)

        def ready(result: tuple[Feed, dict]) -> None:
            if visit == self._visit:
                clear_layout(self.items)
                self._show(*result)
                self.scroll.verticalScrollBar().setValue(0)

        def failed(error: str) -> None:
            if visit != self._visit:
                return
            clear_layout(self.items)
            empty = EmptyState(
                "Não deu para abrir", last_line(error, "O repositório não respondeu."), "Tentar de novo"
            )
            empty.action_requested.connect(self._load)
            self.items.addWidget(empty)
            self.items.addStretch(1)

        run_in_background(self, read, ready, failed)

    def _load_more(self, more: QPushButton) -> None:
        more.setEnabled(False)
        more.setText("Carregando...")
        visit, repository_id, url = self._visit, self._loaded_repository, self._next_url

        def ready(result: tuple[Feed, dict]) -> None:
            if visit != self._visit:
                return
            # The last two items are the button and the stretch below it.
            self.items.takeAt(self.items.count() - 1)
            self.items.takeAt(self.items.count() - 1)
            more.deleteLater()
            self._show(*result)

        def failed(error: str) -> None:
            if visit == self._visit:
                more.setEnabled(True)
                more.setText("Carregar mais")
                toast(self, last_line(error, "O repositório não respondeu."))

        run_in_background(
            self,
            lambda: (self.service.open_feed(repository_id, url), self.service.saved_books(repository_id)),
            ready,
            failed,
        )

    def _show(self, feed: Feed, saved: dict[tuple[str, str], int]) -> None:
        self._search_url = feed.search_url or self._search_url
        self._next_url = feed.next_url
        first = self.items.count() == 0
        self._fill(feed.entries, saved)
        if first and not feed.entries:
            if len(self.trail) == 1 and self.service.is_extensions(self._loaded_repository):
                empty = EmptyState("Nenhuma extensão instalada", "Instale uma para ver as fontes dela aqui.", "Ver extensões")
                empty.action_requested.connect(self.show_extensions)
                self.items.addWidget(empty)
            else:
                self.items.addWidget(EmptyState("Nada por aqui", "Volte ou tente outra busca."))

    def _fill(self, entries: list[Entry], saved: dict[tuple[str, str], int]) -> None:
        """A site may send thousands at once, and each one here is a dozen widgets."""
        for entry in entries[:SHOWN_AT_ONCE]:
            self.items.addWidget(self._row(entry, saved))
        rest = entries[SHOWN_AT_ONCE:]
        if rest:

            def show_rest() -> None:
                while (item := self.items.takeAt(self.items.count() - 1)) and not item.widget():
                    pass
                more.deleteLater()
                self._fill(rest, saved)

            more = button("Mostrar mais", show_rest, "download")
            self.items.addWidget(more, 0, Qt.AlignmentFlag.AlignCenter)
        elif self._next_url:
            more = button("Carregar mais", lambda: self._load_more(more), "download")
            self.items.addWidget(more, 0, Qt.AlignmentFlag.AlignCenter)
        self.items.addStretch(1)

    def _row(self, entry: Entry, saved: dict[tuple[str, str], int]) -> QFrame:
        frame, layout = _entry_frame()
        cover = QLabel()
        cover.setFixedSize(*COVER_SIZE)
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover.setPixmap(icon("book", "muted").pixmap(24, 24))
        layout.addWidget(cover)
        if entry.cover_url:
            self._load_cover(cover, entry.cover_url)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addStretch(1)
        texts.addWidget(ElidedLabel(entry.title, "TaskTitle"))
        for text in (entry.author, entry.summary):
            if text:
                texts.addWidget(ElidedLabel(text, "Muted"))
        texts.addStretch(1)
        layout.addLayout(texts, 1)
        if entry.pages_url:
            layout.addWidget(button("Ler", lambda: self.read_online(entry), "book", primary=True))
        for item in entry.downloads:
            layout.addWidget(self._download_button(entry, item, saved.get((entry.id, item.kind))))
        if entry.feed_url and not entry.pages_url and not entry.downloads:
            layout.addWidget(button("Abrir", lambda: self._enter(entry), "right"))
        elif not (entry.pages_url or entry.downloads):
            layout.addWidget(label("Formato não aceito", wrap=False))
        return frame

    def _load_cover(self, cover: QLabel, url: str) -> None:
        visit, repository_id = self._visit, self._loaded_repository
        ratio = self.devicePixelRatioF()

        def read() -> QImage:
            if visit != self._visit:
                return QImage()
            image = read_image(self.service.cover(repository_id, url))
            if image.isNull():
                return image
            width, height = (round(side * ratio) for side in COVER_SIZE)
            if image.width() < width and image.height() < height:
                return image
            return image.scaled(
                width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )

        def ready(image: QImage) -> None:
            if not image.isNull():
                pixmap = QPixmap.fromImage(image)
                pixmap.setDevicePixelRatio(ratio)
                cover.setPixmap(pixmap)

        run_in_background(cover, read, ready, pool=self._cover_pool)

    # Reading

    def read_online(self, entry: Entry) -> None:
        book = self.service.read_online(self._loaded_repository, entry)
        self.shelf_changed.emit()
        self.read_requested.emit(book.id)

    def _download_button(self, entry: Entry, item: Download, book_id: int | None) -> QPushButton:
        repository_id = self._loaded_repository
        key = (item.url, item.kind)
        widget = QPushButton()

        def show_saved(saved_id: int) -> None:
            widget.setText(f"Ler {item.kind.upper()}")
            widget.setIcon(icon("book"))
            widget.setToolTip("Já está na sua estante")
            widget.setEnabled(True)
            widget.setProperty("book_id", saved_id)

        def show_idle() -> None:
            widget.setText(f"Baixar {item.kind.upper()}")
            widget.setIcon(icon("download"))
            widget.setEnabled(True)

        def show_busy() -> None:
            widget.setText(f"Baixando {self._downloading.get(key, 0)}%")
            widget.setEnabled(False)

        def progress(percent: int) -> None:  # runs in the thread of the download
            self._downloading[key] = percent

        def done(book) -> None:
            self._downloading.pop(key, None)
            self.shelf_changed.emit()
            toast(self, f"Na estante: {book.title}")
            if isValid(widget):
                show_saved(book.id)

        def failed(error: str) -> None:
            self._downloading.pop(key, None)
            toast(self, last_line(error, "Falha ao baixar."))
            if isValid(widget):
                show_idle()

        def click() -> None:
            if saved_id := widget.property("book_id"):
                self.read_requested.emit(saved_id)
                return
            self._downloading[key] = 0
            show_busy()
            follow()
            run_in_background(
                self, lambda: self.service.download(repository_id, entry, item, progress), done, failed
            )

        def follow() -> None:
            self._follow(widget, key, repository_id, entry, item, show_busy, show_saved, show_idle)

        widget.clicked.connect(lambda _checked=False: click())
        if book_id:
            show_saved(book_id)
        elif key in self._downloading:
            show_busy()
            follow()
        else:
            show_idle()
        return widget

    def _follow(self, widget, key, repository_id, entry, item, show_busy, show_saved, show_idle) -> None:
        """Show the percentage. It also works when the page is left and opened again during the download."""

        def check() -> None:
            if key in self._downloading:
                show_busy()
                return
            timer.stop()
            book_id = self.service.saved_books(repository_id).get((entry.id, item.kind))
            if book_id:
                show_saved(book_id)
            else:
                show_idle()

        timer = QTimer(widget)
        timer.setInterval(500)
        timer.timeout.connect(check)
        timer.start()


def _entry_frame() -> tuple[QFrame, QHBoxLayout]:
    frame = QFrame()
    frame.setObjectName("TaskCard")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(12, 7, 10, 7)
    layout.setSpacing(12)
    return frame, layout

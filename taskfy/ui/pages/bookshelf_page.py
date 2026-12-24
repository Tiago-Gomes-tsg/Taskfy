from __future__ import annotations

from PySide6.QtCore import QPoint, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Book
from taskfy.core.services.book_service import PAGE_KINDS
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.page_reader import PageReader
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    last_line,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.pages.catalog_panel import CatalogPanel
from taskfy.ui.utils.file_picker import pick_book_file
from taskfy.ui.utils.worker import run_in_background

KIND_FILTERS = (
    ("Todos", ()),
    ("EPUB", ("epub",)),
    ("PDF", ("pdf",)),
    ("Mangás e quadrinhos", PAGE_KINDS),
)
KIND_NAMES = {"cbz": "Quadrinho", "online": "Leitura online"}


class BookshelfPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.service = services.book_service
        self.book: Book | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self.refresh)
        self._build()

    def _build(self) -> None:
        self.mode_buttons = tab_bar(
            (("shelf", "Minha estante", "book"), ("catalog", "Repositórios", "download")), self.set_mode
        )
        scan = button("Procurar na pasta", self.sync_library, "search")
        scan.setToolTip(f"Adiciona os arquivos que você colocou em {self.services.config.books_dir}")
        root = page_layout(
            self,
            "Estante",
            *self.mode_buttons.values(),
            scan,
            button("Importar arquivo", self.import_book, "plus", primary=True),
        )
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar por título ou autor")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _text: self._debounce.start())
        self.kind_filter = QComboBox()
        self.kind_filter.setAccessibleName("Formato")
        self.kind_filter.setToolTip("Formato")
        self.kind_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.kind_filter.setMinimumContentsLength(6)
        for text, kinds in KIND_FILTERS:
            self.kind_filter.addItem(text, kinds)
        self.kind_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        filters = row(self.search_input, self.kind_filter)
        filters.setStretch(0, 1)
        scroll, self.items = scroll_column()
        self.shelf = QWidget()
        self.shelf.setMinimumWidth(224)
        shelf = QVBoxLayout(self.shelf)
        shelf.setContentsMargins(0, 0, 0, 0)
        shelf.setSpacing(10)
        shelf.addLayout(filters)
        shelf.addWidget(scroll, 1)
        library = QWidget()
        body = QHBoxLayout(library)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        body.addWidget(self.shelf, 2)
        body.addWidget(self._build_reader(), 3)
        self.catalog = CatalogPanel(self.services)
        self.catalog.shelf_changed.connect(self._changed)
        self.catalog.read_requested.connect(self._read_from_catalog)
        self.stack = QStackedWidget()
        self.stack.addWidget(library)
        self.stack.addWidget(self.catalog)
        root.addWidget(self.stack, 1)
        self.mode_buttons["shelf"].setChecked(True)

    def set_mode(self, key: str) -> None:
        check_tab(self.mode_buttons, key)
        self.stack.setCurrentIndex(list(self.mode_buttons).index(key))
        self.refresh()

    def _read_from_catalog(self, book_id: int) -> None:
        self.set_mode("shelf")
        self.open_book(book_id)

    def _build_reader(self) -> QFrame:
        self.reader_title = ElidedLabel("Leitor", "SectionTitle")
        self.reader_text = QTextEdit()
        self.reader_text.setReadOnly(True)
        self.reader_text.setPlaceholderText("Escolha um livro para ler o texto aqui.")
        self.progress_input = QSpinBox()
        self.progress_input.setRange(0, 100)
        self.progress_input.setSuffix("% lido")
        self.progress_input.setKeyboardTracking(False)
        self.progress_input.valueChanged.connect(self.save_progress)
        self.reader_buttons: list[QPushButton] = [
            button("Abrir arquivo", self.open_file, "book"),
            button("Criar tarefa", self.create_task_from_selection, "tasks"),
            button("Criar flashcard", self.create_flashcard_from_selection, "cards"),
        ]
        self.reader_buttons[1].setToolTip("Usa o trecho selecionado como descrição")
        self.reader_buttons[2].setToolTip("Usa o trecho selecionado como pergunta")
        self.view_button = button("Ver páginas", self.switch_view, "image")
        self.page_reader = PageReader(self.services)
        self.page_reader.progress_changed.connect(self._page_read)
        self.page_reader.expand_requested.connect(lambda: self.shelf.setVisible(self.shelf.isHidden()))
        self.reader_stack = QStackedWidget()
        self.reader_stack.addWidget(self.reader_text)
        self.reader_stack.addWidget(self.page_reader)
        header = row(self.reader_title, self.progress_input)
        header.setStretch(0, 1)
        reader, layout = card("", header, self.reader_stack)
        layout.setStretchFactor(self.reader_stack, 1)
        layout.addLayout(row(*self.reader_buttons, self.view_button, 1))
        self._set_book(None)
        return reader

    def refresh(self) -> None:
        if self.stack.currentWidget() is self.catalog:
            self.catalog.refresh()
            return
        self._refresh_shelf()

    @refills(lambda self: self.items)
    def _refresh_shelf(self) -> None:
        books = self.service.list_books(
            search=self.search_input.text().strip() or None, kinds=self.kind_filter.currentData()
        )
        clear_layout(self.items)
        for book in books:
            self.items.addWidget(self._row(book))
        if not books:
            if self.search_input.text().strip() or self.kind_filter.currentData():
                empty = EmptyState("Nenhum livro encontrado", "Mude a busca ou o filtro.")
            else:
                empty = EmptyState("Estante vazia", "Importe um EPUB, PDF ou CBZ, ou abra Repositórios.", "Importar arquivo")
                empty.action_requested.connect(self.import_book)
            self.items.addWidget(empty)
        self.items.addStretch(1)

    def _row(self, book: Book) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 8, 8, 8)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(("★ " if book.favorite else "") + book.title, "TaskTitle"))
        author = book.author or "Autor desconhecido"
        texts.addWidget(ElidedLabel(f"{author}  ·  {KIND_NAMES.get(book.kind, book.kind.upper())}  ·  {book.progress_percent}% lido", "Muted"))
        layout.addLayout(texts, 1)
        layout.addWidget(button("Ler", lambda: self.open_book(book.id)))
        more = button("", lambda: self.show_menu(book, more.mapToGlobal(QPoint(0, more.height()))), "more")
        more.setToolTip("Mais ações")
        layout.addWidget(more)
        return frame

    def show_menu(self, book: Book, position: QPoint) -> None:
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        actions = [
            ("Tirar dos favoritos" if book.favorite else "Favoritar", "heart", lambda: self.toggle_favorite(book.id)),
            ("Criar tarefa de leitura", "tasks", lambda: self.create_task_from_book(book)),
            ("Editar título e autor", "edit", lambda: self.edit_book(book)),
            ("Arquivar", "archive", lambda: self.archive_book(book.id)),
            ("Excluir", "delete", lambda: self.confirm_delete_book(book)),
        ]
        if book.kind not in PAGE_KINDS:
            actions.insert(3, ("Extrair o texto de novo", "restore", lambda: self.open_book(book.id, force=True)))
        for text, icon_name, callback in actions:
            menu.addAction(icon(icon_name), text).triggered.connect(lambda _checked=False, run=callback: run())
        menu.popup(position)

    def _changed(self, message: str = "") -> None:
        if message:
            toast(self, message)
        self._refresh_shelf()
        self.data_changed.emit()

    def import_book(self) -> None:
        path = pick_book_file(self)
        if not path:
            return

        def done(book: object) -> None:
            self._changed(f"Livro importado: {book.title}")
            self.open_book(book.id)

        run_busy(self, "Importando livro...", lambda: self.service.import_book(path), done, "Falha ao importar.")

    def sync_library(self) -> None:
        run_busy(
            self,
            "Procurando livros...",
            self.service.sync_library,
            lambda count: self._changed(f"{count} livro(s) novo(s)." if count else "Nenhum livro novo na pasta."),
        )

    def open_book(self, book_id: int, *, force: bool = False, as_text: bool = False) -> None:
        try:
            self._set_book(self.service.get(book_id))
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        if self.book.kind in PAGE_KINDS:
            self.page_reader.open_book(self.book)
            return
        self.reader_text.setPlainText("Extraindo o texto...")

        def read() -> str | None:
            """None when the PDF is a comic, to be read by page."""
            if not (force or as_text) and self.services.reading_service.opens_as_pages(self.service.get(book_id)):
                return None
            return self.service.read_text(book_id, force_refresh=force)

        def show(text: str | None) -> None:
            # A slower book may finish after another one was opened.
            if not self.book or self.book.id != book_id or self.reader_stack.currentWidget() is self.page_reader:
                return
            if text is None:
                self.switch_view()
            else:
                self.reader_text.setPlainText(text.strip() or "Este arquivo não tem texto pesquisável.")

        run_in_background(
            self,
            read,
            show,
            lambda error: show(
                f"Não foi possível extrair o texto.\n\n{last_line(error, '')}\n\nVocê ainda pode abrir o arquivo."
            ),
        )

    def switch_view(self) -> None:
        """Change a PDF between its pages and its text."""
        if self.reader_stack.currentWidget() is self.page_reader:
            self.services.reading_service.prefer_text(self.book)
            self.open_book(self.book.id, as_text=True)
            return
        self._set_book(self.service.get(self.book.id), by_page=True)
        self.page_reader.open_book(self.book)

    def _set_book(self, book: Book | None, *, by_page: bool = False) -> None:
        self.book = book
        self.reader_title.setText(book.title if book else "Leitor")
        by_page = by_page or book is not None and book.kind in PAGE_KINDS
        self.view_button.setVisible(book is not None and book.kind == "pdf")
        self.view_button.setText("Ver texto" if by_page else "Ver páginas")
        self.page_reader.close_book()
        self.reader_stack.setCurrentWidget(self.page_reader if by_page else self.reader_text)
        if not by_page:
            self.shelf.show()
        open_file, create_task, create_flashcard = self.reader_buttons
        open_file.setVisible(book is not None and book.kind != "online")
        create_task.setVisible(book is not None)
        create_flashcard.setVisible(book is not None and not by_page)
        self.progress_input.setVisible(book is not None and not by_page)
        self.progress_input.blockSignals(True)
        self.progress_input.setValue(book.progress_percent if book else 0)
        self.progress_input.blockSignals(False)
        if not book:
            self.reader_text.clear()

    def _page_read(self, book: Book) -> None:
        self.book = book
        # The list is behind the reader and is redrawn when the reading pauses.
        self._debounce.start()

    def open_file(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.book.file_path))

    def save_progress(self, value: int) -> None:
        self.book = self.service.update_progress(self.book.id, value)
        self._changed()

    def toggle_favorite(self, book_id: int) -> None:
        self.service.toggle_favorite(book_id)
        self._changed()

    def edit_book(self, book: Book) -> None:
        def save(values: dict) -> None:
            updated = self.service.update_metadata(book.id, values["title"], values["author"])
            if self.book and self.book.id == book.id:
                self.reader_title.setText(updated.title)
            self._changed("Livro atualizado.")

        open_form(
            self,
            "Editar livro",
            [Field("title", "Título", book.title), Field("author", "Autor", book.author)],
            save,
        )

    def archive_book(self, book_id: int) -> None:
        self.service.archive(book_id)
        if self.book and self.book.id == book_id:
            self._set_book(None)
        self._changed("Livro arquivado.")

    def confirm_delete_book(self, book: Book) -> None:
        def delete() -> None:
            try:
                self.service.delete(book.id)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            if self.book and self.book.id == book.id:
                self._set_book(None)
            self._changed("Livro excluído.")

        confirm(
            self,
            "Excluir livro?",
            f"{book.title}\n\nEle sai da estante e a cópia guardada pelo Taskfy, se houver, é apagada. "
            "O arquivo original que você importou não muda.",
            "Excluir livro",
            delete,
        )

    def create_task_from_book(self, book: Book, title: str = "", description: str = "") -> None:
        self.services.task_service.create_task(
            {
                "title": (title or f"Ler {book.title}")[:120],
                "description": description,
                "book_id": book.id,
                "icon_name": "book",
            }
        )
        self._changed("Tarefa criada e ligada ao livro.")

    def create_task_from_selection(self) -> None:
        excerpt = self._selected_excerpt()
        title = f"Revisar trecho de {self.book.title}" if excerpt else ""
        self.create_task_from_book(self.book, title, excerpt)

    def create_flashcard_from_selection(self) -> None:
        excerpt = self._selected_excerpt()
        if not excerpt:
            toast(self, "Selecione um trecho do texto primeiro.")
            return
        service = self.services.flashcard_service
        decks = service.list_decks() or [service.get_or_create_deck("Leituras")]

        def save(values: dict) -> None:
            service.create_card(values["deck"], values["front"], values["back"])
            self._changed("Flashcard criado.")

        open_form(
            self,
            "Novo flashcard",
            [
                Field("front", "Pergunta", "", "text", hint="O que você quer lembrar sobre este trecho?"),
                Field("back", "Resposta", excerpt, "text"),
                Field("deck", "Baralho", None, "choice", options=tuple((deck.name, deck.id) for deck in decks)),
            ],
            save,
        )

    def _selected_excerpt(self) -> str:
        text = self.reader_text.textCursor().selectedText().replace("\u2029", "\n")
        return " ".join(text.split())[:2_000]

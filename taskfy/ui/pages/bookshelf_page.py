from __future__ import annotations

import re
import threading
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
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
from taskfy.core.services.book_service import PAGE_KINDS, Imported
from taskfy.core.shelf import CATEGORIES, category_of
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
    label,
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
from taskfy.ui.utils.file_picker import pick_book_files, pick_book_folder
from taskfy.ui.utils.outside import open_book_file
from taskfy.ui.utils.worker import run_in_background

KIND_FILTERS = (
    ("Todos", ()),
    ("EPUB", ("epub",)),
    ("PDF", ("pdf",)),
    ("Mangás e quadrinhos", PAGE_KINDS),
)
KIND_NAMES = {"cbz": "CBZ", "online": "Leitura online"}


def size_text(size: int) -> str:
    return f"{size / 1e9:.1f} GB".replace(".", ",") if size >= 1e9 else f"{max(1, round(size / 1e6))} MB"


def import_text(result: Imported) -> str:
    """What to say when an import ends."""
    if len(result.added) == 1 and not (result.already or result.failed or result.stopped):
        return f"Livro importado: {result.added[0].title}"
    if not result.added and len(result.failed) == 1 and not result.already:
        return f"{result.failed[0][0]}: {result.failed[0][1]}"
    parts = [f"{len(result.added)} {'importado' if len(result.added) == 1 else 'importados'}"]
    if result.already:
        parts.append(f"{result.already} já {'estava' if result.already == 1 else 'estavam'} na Estante")
    if result.failed:
        parts.append(f"{len(result.failed)} não {'entrou' if len(result.failed) == 1 else 'entraram'}")
    return ("Importação parada: " if result.stopped else "") + ", ".join(parts) + "."


class BookshelfPage(QWidget):
    data_changed = Signal()
    _import_moved = Signal(int, int)  # From the thread that imports.

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.service = services.book_service
        self.book: Book | None = None
        self.category = ""  # The folder that is open. Empty at the start of the shelf.
        self.collection = ""  # The folder open inside the category.
        self._stop_import: threading.Event | None = None
        self._import_moved.connect(self._show_import)
        QApplication.instance().aboutToQuit.connect(self.stop_import)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self.refresh)
        self._build()

    def _build(self) -> None:
        self.mode_buttons = tab_bar(
            (("shelf", "Minha estante", "book"), ("catalog", "Repositórios", "download")), self.set_mode
        )
        scan = button(
            "", self.sync_library, "restore",
            tooltip=f"Procurar na pasta: adiciona os arquivos que você colocou em {self.services.config.books_dir}",
        )  # fmt: skip
        root = page_layout(
            self,
            "Estante",
            *self.mode_buttons.values(),
            scan,
            button("Importar pasta", self.import_folder, "folder", tooltip="Importa tudo o que houver dentro. Cada pasta vira uma coleção"),
            button("Importar arquivo", self.import_book, "plus", primary=True),
        )
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar por título, autor ou coleção")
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
        self.back_button = button("", self.go_back, "left", tooltip="Voltar")
        self.place_label = ElidedLabel("", "SectionTitle")
        self.place_bar = QWidget()
        place = row(self.back_button, self.place_label)
        place.setContentsMargins(0, 0, 0, 0)
        place.setStretch(1, 1)
        self.place_bar.setLayout(place)
        self.import_label = ElidedLabel("", "Muted")
        self.import_bar = QWidget()
        importing = row(self.import_label, button("Parar", self.stop_import, "close"))
        importing.setContentsMargins(0, 0, 0, 0)
        importing.setStretch(0, 1)
        self.import_bar.setLayout(importing)
        self.import_bar.hide()
        self.shelf = QWidget()
        self.shelf.setMinimumWidth(224)
        shelf = QVBoxLayout(self.shelf)
        shelf.setContentsMargins(0, 0, 0, 0)
        shelf.setSpacing(10)
        shelf.addWidget(self.import_bar)
        shelf.addLayout(filters)
        shelf.addWidget(self.place_bar)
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
        self.page_reader.chapter_opened.connect(self._read_from_catalog)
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
        clear_layout(self.items)
        search, kinds = self.search_input.text().strip(), self.kind_filter.currentData()
        self.place_bar.setVisible(bool(self.category) and not (search or kinds))
        if search or kinds:  # A search looks into every folder.
            books = self.service.list_books(search=search or None, kinds=kinds)
            for book in books:
                self.items.addWidget(self._row(book))
            if not books:
                self.items.addWidget(EmptyState("Nenhum livro encontrado", "Mude a busca ou o filtro."))
        else:
            self._show_folder(self.service.folders())
        self.items.addStretch(1)

    def _show_folder(self, folders: dict[str, list[Book]]) -> None:
        if not any(folders.values()):
            self.category = self.collection = ""
            self.place_bar.hide()
            empty = EmptyState("Estante vazia", "Importe um EPUB, PDF, CBZ ou CBR, ou abra Repositórios.", "Importar arquivo")
            empty.action_requested.connect(self.import_book)
            self.items.addWidget(empty)
            return
        if not self.category:
            for category, name in CATEGORIES.items():
                self.items.addWidget(self._folder(name, folders[category], lambda chosen=category: self.open_folder(chosen)))
            reading = [book for books in folders.values() for book in books if 0 < book.progress_percent < 100]
            if reading:
                self.items.addSpacing(6)
                self.items.addWidget(label("Continuar lendo", "SectionTitle", wrap=False))
            for book in sorted(reading, key=lambda book: book.updated_at, reverse=True)[:3]:
                self.items.addWidget(self._row(book))
            return
        inside = self.service.collections(folders[self.category])
        if self.collection not in inside:  # Its last book left.
            self.collection = ""
        name = CATEGORIES[self.category]
        self.place_label.setText(f"{name}  ›  {self.collection}" if self.collection else name)
        self.back_button.setAccessibleName(f"Voltar para {name if self.collection else 'a Estante'}")
        if not self.collection:
            for collection, books in inside.items():
                if collection:
                    self.items.addWidget(self._folder(collection, books, lambda chosen=collection: self.open_folder(self.category, chosen)))
        for book in self.service.in_order(inside.get(self.collection, [])):
            self.items.addWidget(self._row(book))
        if not inside:
            self.items.addWidget(EmptyState("Nada aqui ainda", "Em Mais ações de qualquer livro, use Mudar de pasta para trazer ele para cá."))

    def _folder(self, name: str, books: list[Book], opened) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 8, 8, 8)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(name, "TaskTitle"))
        read = sum(book.progress_percent == 100 for book in books)
        amount = f"{len(books)} {'item' if len(books) == 1 else 'itens'}" if books else "Vazia"
        texts.addWidget(ElidedLabel(amount + (f"  ·  {read} {'lido' if read == 1 else 'lidos'}" if read else ""), "Muted"))
        layout.addLayout(texts, 1)
        show = button("Abrir", opened, "folder")
        show.setAccessibleName(f"Abrir a pasta {name}")
        layout.addWidget(show)
        if self.category:
            more = button("", lambda: self.show_collection_menu(name, books, more.mapToGlobal(QPoint(0, more.height()))), "more")
            more.setToolTip("Mais ações")
            layout.addWidget(more)
        return frame

    def open_folder(self, category: str, collection: str = "") -> None:
        self.category, self.collection = category, collection
        self._refresh_shelf()
        self.back_button.setFocus()

    def go_back(self) -> None:
        if self.collection:
            self.collection = ""
        else:
            self.category = ""
        self._refresh_shelf()

    def _add_categories(self, menu: QMenu, books: list[Book]) -> None:
        """The folders to move to. The one where everything already is comes marked."""
        choices = menu.addMenu(icon("folder"), "Mudar de pasta")
        now = {category_of(book) for book in books}
        for category, name in CATEGORIES.items():
            action = choices.addAction(name)
            action.setCheckable(True)
            action.setChecked(now == {category})
            action.triggered.connect(lambda _checked=False, chosen=category: self.move_books(books, chosen))

    def move_books(self, books: list[Book], category: str) -> None:
        self.service.place([book.id for book in books], category=category)
        self._changed(f"Agora em {CATEGORIES[category]}.")

    def show_collection_menu(self, name: str, books: list[Book], position: QPoint) -> None:
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        self._add_categories(menu, books)
        menu.addAction(icon("edit"), "Mudar o nome da coleção").triggered.connect(lambda: self.rename_collection(name, books))
        menu.popup(position)

    def rename_collection(self, name: str, books: list[Book]) -> None:
        def save(values: dict) -> None:
            self.service.place([book.id for book in books], collection=values["name"])
            self._changed("Coleção atualizada.")

        open_form(self, "Mudar o nome da coleção", [Field("name", "Nome", name, limit=80, hint="Vazio desfaz a coleção. Os livros continuam na Estante.")], save)

    def _row(self, book: Book) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 8, 8, 8)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        # The names of a series differ in the number, which comes before notes such as the year.
        name = (book.collection and re.sub(r"(\s*\([^()]*\))+$", "", book.title)) or book.title
        title = ElidedLabel(("★ " if book.favorite else "") + name, "TaskTitle")
        if book.collection:
            title.elide = Qt.TextElideMode.ElideLeft
        texts.addWidget(title)
        author = f"{book.author or 'Autor desconhecido'}  ·  " if book.author or category_of(book) == "book" else ""
        kind = Path(book.file_path).suffix[1:].upper() if book.kind == "cbz" else KIND_NAMES.get(book.kind, book.kind.upper())
        state = "Arquivo não encontrado" if self.service.is_missing(book) else f"{book.progress_percent}% lido"
        texts.addWidget(ElidedLabel(f"{author}{kind}  ·  {state}", "Muted"))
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
            ("Editar título, autor e coleção", "edit", lambda: self.edit_book(book)),
            ("Arquivar", "archive", lambda: self.archive_book(book.id)),
            ("Excluir", "delete", lambda: self.confirm_delete_book(book)),
        ]
        if book.kind not in PAGE_KINDS:
            actions.insert(3, ("Extrair o texto de novo", "restore", lambda: self.open_book(book.id, force=True)))
        self._add_categories(menu, [book])
        for text, icon_name, callback in actions:
            menu.addAction(icon(icon_name), text).triggered.connect(lambda _checked=False, run=callback: run())
        menu.popup(position)

    def _changed(self, message: str = "") -> None:
        if message:
            toast(self, message)
        self._refresh_shelf()
        self.data_changed.emit()

    def import_book(self) -> None:
        if not self._importing() and (paths := pick_book_files(self)):
            # What comes in while a collection is open goes into it.
            self._import([(path, self.collection) for path in paths])

    def import_folder(self) -> None:
        if self._importing() or not (folder := pick_book_folder(self)):
            return

        def found(files: list[tuple[Path, str]]) -> None:
            if not files:
                toast(self, "Esta pasta não tem EPUB, PDF, CBZ nem CBR.")
                return
            size = sum(path.stat().st_size for path, _collection in files if path.is_file())
            confirm(
                self,
                "Importar esta pasta?",
                f"{folder.name}: {len(files)} {'arquivo' if len(files) == 1 else 'arquivos'}, {size_text(size)}.\n\n"
                "O Taskfy lê os arquivos de onde estão, sem copiar, e cada pasta vira uma coleção na Estante.",
                "Importar",
                lambda: self._import(files),
                destructive=False,
            )

        run_busy(self, "Procurando livros...", lambda: self.service.importable(folder), found)

    def _importing(self) -> bool:
        if self._stop_import:
            toast(self, "Espere a importação de agora terminar.")
        return self._stop_import is not None

    def _import(self, files: list[tuple[Path, str]]) -> None:
        """It goes on behind the page, because a large collection takes minutes."""
        self._stop_import = stop = threading.Event()
        self._show_import(0, len(files))
        self.import_bar.show()

        def ended() -> None:
            self._stop_import = None
            self.import_bar.hide()

        def done(result: Imported) -> None:
            ended()
            self._changed(import_text(result))
            if len(files) == 1 and result.added:
                self.open_book(result.added[0].id)
            elif len(result.failed) > 1 or result.failed and len(files) > 1:
                names = "\n".join(f"{name}: {why}" for name, why in result.failed[:12])
                more = f"\ne mais {len(result.failed) - 12}" if len(result.failed) > 12 else ""
                confirm(self, "Arquivos que não entraram", names + more, "Tentar de novo", lambda: self._import(files), destructive=False)

        def failed(error: str) -> None:
            ended()
            toast(self, last_line(error, "Falha ao importar."))

        run_in_background(self, lambda: self.service.import_many(files, self._import_moved.emit, stop.is_set), done, failed)

    def stop_import(self) -> None:
        if self._stop_import:
            self._stop_import.set()
            self.import_label.setText("Parando...")

    def _show_import(self, done: int, total: int) -> None:
        if self._stop_import and not self._stop_import.is_set():
            self.import_label.setText("Importando..." if total == 1 else f"Importando {done + 1} de {total}")
            if done and done % 5 == 0:
                self._refresh_shelf()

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
        open_book_file(self, self.book.file_path)

    def save_progress(self, value: int) -> None:
        self.book = self.service.update_progress(self.book.id, value)
        self._changed()

    def toggle_favorite(self, book_id: int) -> None:
        self.service.toggle_favorite(book_id)
        self._changed()

    def edit_book(self, book: Book) -> None:
        def save(values: dict) -> None:
            updated = self.service.update_metadata(book.id, values["title"], values["author"])
            if values["collection"].strip() != book.collection:
                self.service.place([book.id], collection=values["collection"])
            if self.book and self.book.id == book.id:
                self.reader_title.setText(updated.title)
            self._changed("Livro atualizado.")

        open_form(
            self,
            "Editar livro",
            [
                Field("title", "Título", book.title),
                Field("author", "Autor", book.author),
                Field("collection", "Coleção", book.collection, limit=80, hint="Uma pasta dentro da categoria, como o nome de uma série."),
            ],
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
            f"{book.title}\n\n"
            + (
                "Ele sai da Estante, e a cópia guardada pelo Taskfy é apagada."
                if book.internal_copy
                else "Ele sai da Estante."
                if book.kind == "online"
                else "Ele sai da Estante. O seu arquivo não é apagado: continua onde está."
            ),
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

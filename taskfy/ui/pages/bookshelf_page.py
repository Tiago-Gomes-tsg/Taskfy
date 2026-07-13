from __future__ import annotations

from PySide6.QtCore import QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Book
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_book_file
from taskfy.ui.utils.worker import Worker


class BookshelfPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.thread_pool = QThreadPool.globalInstance()
        self.loading = None
        self.import_worker = None
        self.reader_worker = None
        self.selected_book_id: int | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Estante Virtual")
        title.setObjectName("PageTitle")
        import_button = QPushButton("Importar EPUB/PDF")
        import_button.setObjectName("PrimaryButton")
        import_button.setIcon(icon("book"))
        import_button.clicked.connect(self.import_book)
        sync_button = QPushButton("Sincronizar pasta")
        sync_button.setProperty("buttonRole", "toolbar")
        sync_button.setIcon(icon("download"))
        sync_button.clicked.connect(self.sync_library)
        header.addWidget(title, 1)
        header.addWidget(sync_button)
        header.addWidget(import_button)
        root.addLayout(header)

        folder = QLabel(f"Pasta local da estante: {self.services.config.books_dir}")
        folder.setObjectName("Muted")
        folder.setWordWrap(True)
        root.addWidget(folder)

        filters = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar por titulo ou autor")
        self.search_input.textChanged.connect(lambda: self._debounce.start())
        self.kind_filter = QComboBox()
        self.kind_filter.addItem("EPUBs e PDFs", None)
        self.kind_filter.addItem("EPUBs", "epub")
        self.kind_filter.addItem("PDFs", "pdf")
        self.kind_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        filters.addWidget(self.search_input, 1)
        filters.addWidget(self.kind_filter)
        root.addLayout(filters)

        self.notice = InlineNotice()
        root.addWidget(self.notice)

        body = QHBoxLayout()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.list_layout = QVBoxLayout(self.content)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        body.addWidget(self.scroll, 1)

        reader = QFrame()
        reader.setObjectName("Card")
        apply_cartoon_shadow(reader, offset=4)
        reader_layout = QVBoxLayout(reader)
        reader_layout.setContentsMargins(14, 12, 14, 14)
        self.reader_title = QLabel("Leitor")
        self.reader_title.setObjectName("SectionTitle")
        self.book_title_input = QLineEdit()
        self.book_title_input.setPlaceholderText("Titulo do livro")
        self.book_title_input.setEnabled(False)
        self.book_author_input = QLineEdit()
        self.book_author_input.setPlaceholderText("Autor")
        self.book_author_input.setEnabled(False)
        reader_actions = QHBoxLayout()
        self.open_file_button = QPushButton("Arquivo")
        self.open_file_button.setIcon(icon("book"))
        self.open_file_button.setToolTip("Abrir arquivo original")
        self.open_file_button.setEnabled(False)
        self.open_file_button.clicked.connect(self.open_selected_file)
        self.reload_text_button = QPushButton("Reextrair")
        self.reload_text_button.setProperty("buttonRole", "toolbar")
        self.reload_text_button.setIcon(icon("download"))
        self.reload_text_button.setToolTip("Extrair o texto novamente")
        self.reload_text_button.setEnabled(False)
        self.reload_text_button.clicked.connect(lambda: self.reload_selected_book(force=True))
        self.task_from_selection_button = QPushButton("Tarefa")
        self.task_from_selection_button.setProperty("buttonRole", "create")
        self.task_from_selection_button.setToolTip("Criar tarefa a partir do trecho selecionado")
        self.task_from_selection_button.setEnabled(False)
        self.task_from_selection_button.clicked.connect(self.create_task_from_selection)
        self.flashcard_from_selection_button = QPushButton("Flashcard")
        self.flashcard_from_selection_button.setProperty("buttonRole", "toolbar")
        self.flashcard_from_selection_button.setToolTip("Criar flashcard a partir do trecho selecionado")
        self.flashcard_from_selection_button.setEnabled(False)
        self.flashcard_from_selection_button.clicked.connect(self.create_flashcard_from_selection)
        self.save_book_button = QPushButton("Salvar")
        self.save_book_button.setProperty("buttonRole", "edit")
        self.save_book_button.setIcon(icon("edit"))
        self.save_book_button.setEnabled(False)
        self.save_book_button.clicked.connect(self.save_selected_book)
        self.delete_book_button = QPushButton("Excluir")
        self.delete_book_button.setProperty("buttonRole", "danger")
        self.delete_book_button.setIcon(icon("delete"))
        self.delete_book_button.setEnabled(False)
        self.delete_book_button.clicked.connect(self.confirm_delete_selected_book)
        reader_actions.addWidget(self.open_file_button)
        reader_actions.addWidget(self.reload_text_button)
        reader_actions.addWidget(self.task_from_selection_button)
        reader_actions.addWidget(self.flashcard_from_selection_button)
        reader_actions.addWidget(self.save_book_button)
        reader_actions.addWidget(self.delete_book_button)
        reader_actions.addStretch(1)
        self.reader_text = QTextEdit()
        self.reader_text.setReadOnly(True)
        self.progress_input = QSpinBox()
        self.progress_input.setRange(0, 100)
        self.progress_input.setSuffix("%")
        self.progress_input.valueChanged.connect(self.save_progress)
        reader_layout.addWidget(self.reader_title)
        reader_layout.addWidget(self.book_title_input)
        reader_layout.addWidget(self.book_author_input)
        reader_layout.addLayout(reader_actions)
        reader_layout.addWidget(self.reader_text, 1)
        reader_layout.addWidget(QLabel("Progresso"))
        reader_layout.addWidget(self.progress_input)
        body.addWidget(reader, 1)
        root.addLayout(body, 1)

    def refresh(self) -> None:
        self._clear()
        books = self.services.book_service.list_books(
            search=self.search_input.text().strip() or None,
            kind=self.kind_filter.currentData(),
        )
        if not books:
            empty = EmptyState(
                "Nenhum livro importado",
                "Importe um EPUB ou PDF local para comecar sua estante.",
                "Importar livro",
            )
            empty.action_requested.connect(self.import_book)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return
        for book in books:
            self.list_layout.addWidget(self._book_row(book))
        self.list_layout.addStretch(1)

    def _book_row(self, book: Book) -> QFrame:
        row = QFrame()
        row.setObjectName("TaskCard")
        apply_cartoon_shadow(row, offset=3)
        layout = QVBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel(f"{book.title} [{book.kind.upper()}]")
        title.setObjectName("TaskTitle")
        title.setWordWrap(True)
        meta = QLabel(f"{book.author or 'Autor desconhecido'} | {book.progress_percent}% lido")
        meta.setObjectName("Muted")
        actions = QHBoxLayout()
        open_button = QPushButton("Abrir")
        open_button.setIcon(icon("book"))
        open_button.clicked.connect(lambda checked=False, book_id=book.id: self.open_book(book_id))
        favorite = QPushButton("Favorito" if book.favorite else "Favoritar")
        favorite.setProperty("buttonRole", "toolbar")
        favorite.clicked.connect(lambda checked=False, book_id=book.id: self.toggle_favorite(book_id))
        task_button = QPushButton("Criar tarefa")
        task_button.setProperty("buttonRole", "create")
        task_button.clicked.connect(lambda checked=False, book_id=book.id: self.create_task_from_book(book_id))
        edit_button = QPushButton("Editar")
        edit_button.setProperty("buttonRole", "edit")
        edit_button.clicked.connect(lambda checked=False, book_id=book.id: self.open_book(book_id))
        archive = QPushButton("Arquivar")
        archive.setProperty("buttonRole", "danger")
        archive.clicked.connect(lambda checked=False, book_id=book.id: self.archive_book(book_id))
        delete = QPushButton("Excluir")
        delete.setProperty("buttonRole", "danger")
        delete.clicked.connect(lambda checked=False, book_id=book.id: self.confirm_delete_book(book_id))
        actions.addWidget(open_button)
        actions.addWidget(favorite)
        actions.addWidget(task_button)
        actions.addWidget(edit_button)
        actions.addWidget(archive)
        actions.addWidget(delete)
        layout.addWidget(title)
        layout.addWidget(meta)
        layout.addLayout(actions)
        return row

    def import_book(self) -> None:
        path = pick_book_file(self)
        if not path:
            return
        self.loading = self.window().show_loading("Importando livro local...")
        worker = Worker(self.services.book_service.import_book, path)
        self.import_worker = worker
        worker.signals.finished.connect(self._import_done)
        worker.signals.failed.connect(self._operation_failed)
        self.thread_pool.start(worker)

    def sync_library(self) -> None:
        created = self.services.book_service.sync_library()
        self.notice.show_message(
            f"{created} livro(s) carregado(s) da pasta local."
            if created
            else "Estante local ja esta sincronizada."
        )
        self.data_changed.emit()
        self.refresh()

    def _import_done(self, result: object) -> None:
        self._close_loading()
        self.import_worker = None
        book = result
        self.notice.show_message(f"Livro importado: {getattr(book, 'title', '')}")
        self.data_changed.emit()
        self.refresh()
        if getattr(book, "id", None):
            self.open_book(book.id)

    def open_book(self, book_id: int) -> None:
        self.selected_book_id = book_id
        book = self.services.book_service.get(book_id)
        self.reader_title.setText(book.title)
        self.book_title_input.setEnabled(True)
        self.book_title_input.setText(book.title)
        self.book_author_input.setEnabled(True)
        self.book_author_input.setText(book.author)
        self.open_file_button.setEnabled(True)
        self.reload_text_button.setEnabled(True)
        self.task_from_selection_button.setEnabled(True)
        self.flashcard_from_selection_button.setEnabled(True)
        self.save_book_button.setEnabled(True)
        self.delete_book_button.setEnabled(True)
        self.progress_input.blockSignals(True)
        self.progress_input.setValue(book.progress_percent)
        self.progress_input.blockSignals(False)
        self.reload_selected_book(force=False)

    def reload_selected_book(self, *, force: bool = False) -> None:
        if self.selected_book_id is None:
            return
        self.reader_text.setPlainText("Extraindo texto...")
        worker = Worker(self.services.book_service.read_text, self.selected_book_id, force_refresh=force)
        self.reader_worker = worker
        worker.signals.finished.connect(self._reader_loaded)
        worker.signals.failed.connect(self._reader_failed)
        self.thread_pool.start(worker)

    def _reader_loaded(self, text: object) -> None:
        self.reader_worker = None
        content = str(text).strip()
        self.reader_text.setPlainText(content or "Nenhum texto pesquisavel foi encontrado neste arquivo.")

    def _reader_failed(self, error: str) -> None:
        self.reader_worker = None
        message = error.splitlines()[-1] if error else "Nao foi possivel extrair texto deste livro."
        self.reader_text.setPlainText(
            "Nao foi possivel extrair texto deste arquivo.\n\n"
            f"{message}\n\n"
            "Voce ainda pode abrir o arquivo original pelo botao acima."
        )
        self.notice.show_message(message)

    def open_selected_file(self) -> None:
        if self.selected_book_id is None:
            return
        book = self.services.book_service.get(self.selected_book_id)
        QDesktopServices.openUrl(QUrl.fromLocalFile(book.file_path))

    def save_progress(self, value: int) -> None:
        if self.selected_book_id is None:
            return
        self.services.book_service.update_progress(self.selected_book_id, value)
        self.data_changed.emit()
        self.refresh()

    def toggle_favorite(self, book_id: int) -> None:
        self.services.book_service.toggle_favorite(book_id)
        self.refresh()

    def create_task_from_book(self, book_id: int) -> None:
        book = self.services.book_service.get(book_id)
        self.services.task_service.create_task(
            {
                "title": f"Ler {book.title}",
                "description": f"Leitura vinculada ao documento local {book.title}.",
                "book_id": book.id,
                "icon_name": "book",
            }
        )
        self.notice.show_message("Tarefa de leitura criada e vinculada ao livro.")
        self.data_changed.emit()

    def archive_book(self, book_id: int) -> None:
        self.services.book_service.archive(book_id)
        if self.selected_book_id == book_id:
            self._reset_reader()
        self.data_changed.emit()
        self.refresh()

    def save_selected_book(self) -> None:
        if self.selected_book_id is None:
            return
        try:
            book = self.services.book_service.update_metadata(
                self.selected_book_id,
                self.book_title_input.text(),
                self.book_author_input.text(),
            )
            self.reader_title.setText(book.title)
            self.notice.show_message("Livro atualizado.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def confirm_delete_selected_book(self) -> None:
        if self.selected_book_id is not None:
            self.confirm_delete_book(self.selected_book_id)

    def confirm_delete_book(self, book_id: int) -> None:
        book = self.services.book_service.get(book_id)
        dialog = ConfirmDialog(
            "Excluir livro",
            f"{book.title}\n\nA referencia sera removida da Estante. Se o arquivo for copia interna do Taskfy, ele tambem sera apagado.",
            confirm_text="Excluir livro",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self.delete_book(book_id, overlay))
        overlay.show()

    def delete_book(self, book_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        try:
            self.services.book_service.delete(book_id)
            if self.selected_book_id == book_id:
                self._reset_reader()
            self.notice.show_message("Livro excluido.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def create_task_from_selection(self) -> None:
        if self.selected_book_id is None:
            return
        excerpt = self._selected_excerpt()
        if not excerpt:
            self.notice.show_message("Selecione um trecho no leitor primeiro.")
            return
        book = self.services.book_service.get(self.selected_book_id)
        self.services.task_service.create_task(
            {
                "title": f"Revisar trecho de {book.title}"[:120],
                "description": excerpt,
                "book_id": book.id,
                "icon_name": "book",
            }
        )
        self.notice.show_message("Tarefa criada a partir do trecho selecionado.")
        self.data_changed.emit()

    def create_flashcard_from_selection(self) -> None:
        excerpt = self._selected_excerpt()
        if not excerpt:
            self.notice.show_message("Selecione um trecho no leitor primeiro.")
            return
        deck = self.services.flashcard_service.get_or_create_deck(
            "Leituras",
            "Flashcards criados a partir da Estante Virtual.",
        )
        front = excerpt[:240]
        back = "Explique, contextualize e revise este trecho."
        self.services.flashcard_service.create_card(deck.id, front, back)
        self.notice.show_message("Flashcard criado no baralho Leituras.")
        self.data_changed.emit()

    def _selected_excerpt(self) -> str:
        text = self.reader_text.textCursor().selectedText().replace("\u2029", "\n")
        return " ".join(text.split())[:2_000]

    def _operation_failed(self, error: str) -> None:
        self._close_loading()
        self.import_worker = None
        self.notice.show_message(error.splitlines()[-1] if error else "Operacao nao concluida.")

    def _close_loading(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None

    def _clear(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

    def _reset_reader(self) -> None:
        self.selected_book_id = None
        self.reader_title.setText("Leitor")
        self.book_title_input.clear()
        self.book_title_input.setEnabled(False)
        self.book_author_input.clear()
        self.book_author_input.setEnabled(False)
        self.reader_text.clear()
        self.open_file_button.setEnabled(False)
        self.reload_text_button.setEnabled(False)
        self.task_from_selection_button.setEnabled(False)
        self.flashcard_from_selection_button.setEnabled(False)
        self.save_book_button.setEnabled(False)
        self.delete_book_button.setEnabled(False)

    def _overlay_parent(self) -> QWidget:
        window = self.window()
        if hasattr(window, "centralWidget") and window.centralWidget():
            return window.centralWidget()
        return self
